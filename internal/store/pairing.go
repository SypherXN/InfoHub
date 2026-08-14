package store

import (
	"database/sql"
	"errors"
	"strings"
	"time"

	"github.com/SypherXN/InfoHub/internal/auth"
	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/google/uuid"
)

func (s *Store) expireStalePairingRequests() {
	now := time.Now().UTC().Format(time.RFC3339)
	_, _ = s.db.Exec(`UPDATE enroll_requests SET status='expired' WHERE status='pending' AND expires_at < ?`, now)
}

func (s *Store) CreateEnrollRequest(req models.PairingCreateRequest, ttl time.Duration) (models.PairingCreateResponse, error) {
	s.expireStalePairingRequests()
	if ttl <= 0 {
		ttl = pairingTTL
	}
	hostname := strings.TrimSpace(req.Hostname)
	if hostname == "" {
		hostname = "kiosk"
	}
	if len(hostname) > 128 {
		hostname = hostname[:128]
	}

	now := time.Now().UTC()
	var pending int
	if err := s.db.QueryRow(
		`SELECT COUNT(*) FROM enroll_requests WHERE status='pending' AND expires_at > ?`,
		now.Format(time.RFC3339),
	).Scan(&pending); err != nil {
		return models.PairingCreateResponse{}, err
	}
	if pending >= maxPendingPairing {
		return models.PairingCreateResponse{}, ErrTooMany
	}

	claim, err := auth.NewToken("claim")
	if err != nil {
		return models.PairingCreateResponse{}, err
	}
	id := uuid.NewString()
	expires := now.Add(ttl)
	nowStr := now.Format(time.RFC3339)
	expiresStr := expires.Format(time.RFC3339)

	var code string
	for i := 0; i < pairingCodeAttempts; i++ {
		code, err = auth.NewPairingCode()
		if err != nil {
			return models.PairingCreateResponse{}, err
		}
		_, err = s.db.Exec(
			`INSERT INTO enroll_requests(id, code_hash, claim_token_hash, role, hostname, os, arch, agent_version, status, expires_at, created_at)
			 VALUES (?,?,?,?,?,?,?,?,?,?,?)`,
			id, auth.HashToken(code), auth.HashToken(claim), models.RoleKiosk, hostname, req.OS, req.Arch, req.AgentVersion,
			"pending", expiresStr, nowStr,
		)
		if err == nil {
			return models.PairingCreateResponse{
				RequestID:        id,
				ClaimToken:       claim,
				Code:             code,
				ExpiresAt:        expires,
				PollAfterSeconds: pairingPollIntervalS,
			}, nil
		}
		if !isUniqueViolation(err) {
			return models.PairingCreateResponse{}, err
		}
	}
	return models.PairingCreateResponse{}, ErrConflict
}

func (s *Store) PollEnrollRequest(req models.PairingPollRequest) (models.PairingPollResponse, error) {
	if req.RequestID == "" || req.ClaimToken == "" {
		return models.PairingPollResponse{}, ErrUnauthorized
	}
	claimHash := auth.HashToken(req.ClaimToken)
	var (
		status, role, expiresAt string
		issued                  sql.NullString
		deviceID                sql.NullString
	)
	err := s.db.QueryRow(
		`SELECT status, role, expires_at, issued_credential, device_id FROM enroll_requests WHERE id=? AND claim_token_hash=?`,
		req.RequestID, claimHash,
	).Scan(&status, &role, &expiresAt, &issued, &deviceID)
	if errors.Is(err, sql.ErrNoRows) {
		return models.PairingPollResponse{}, ErrUnauthorized
	}
	if err != nil {
		return models.PairingPollResponse{}, err
	}

	exp, parseErr := time.Parse(time.RFC3339, expiresAt)
	expired := parseErr != nil || time.Now().UTC().After(exp)

	switch status {
	case "pending":
		if expired {
			_, _ = s.db.Exec(`UPDATE enroll_requests SET status='expired' WHERE id=? AND status='pending'`, req.RequestID)
			return models.PairingPollResponse{Status: "expired"}, nil
		}
		return models.PairingPollResponse{Status: "pending"}, nil
	case "approved":
		return s.claimEnrollRequest(req.RequestID, claimHash)
	case "claimed":
		return models.PairingPollResponse{Status: "claimed"}, nil
	case "expired":
		return models.PairingPollResponse{Status: "expired"}, nil
	case "denied":
		return models.PairingPollResponse{Status: "denied"}, nil
	default:
		return models.PairingPollResponse{Status: status}, nil
	}
}

func (s *Store) claimEnrollRequest(id, claimHash string) (models.PairingPollResponse, error) {
	tx, err := s.db.Begin()
	if err != nil {
		return models.PairingPollResponse{}, err
	}
	defer func() { _ = tx.Rollback() }()

	var cred, deviceID, role string
	err = tx.QueryRow(
		`SELECT issued_credential, device_id, role FROM enroll_requests WHERE id=? AND claim_token_hash=? AND status='approved'`,
		id, claimHash,
	).Scan(&cred, &deviceID, &role)
	if errors.Is(err, sql.ErrNoRows) {
		return models.PairingPollResponse{Status: "claimed"}, nil
	}
	if err != nil {
		return models.PairingPollResponse{}, err
	}
	now := time.Now().UTC().Format(time.RFC3339)
	res, err := tx.Exec(
		`UPDATE enroll_requests SET status='claimed', claimed_at=?, issued_credential=NULL WHERE id=? AND status='approved'`,
		now, id,
	)
	if err != nil {
		return models.PairingPollResponse{}, err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return models.PairingPollResponse{Status: "claimed"}, nil
	}
	if err := tx.Commit(); err != nil {
		return models.PairingPollResponse{}, err
	}
	return models.PairingPollResponse{
		Status:     "approved",
		DeviceID:   deviceID,
		Credential: cred,
		Role:       models.Role(role),
	}, nil
}

func (s *Store) ApproveEnrollRequest(code string) (models.PairingApproveResponse, error) {
	s.expireStalePairingRequests()
	normalized, err := auth.NormalizePairingCode(code)
	if err != nil {
		return models.PairingApproveResponse{}, ErrUnauthorized
	}
	codeHash := auth.HashToken(normalized)

	tx, err := s.db.Begin()
	if err != nil {
		return models.PairingApproveResponse{}, err
	}
	defer func() { _ = tx.Rollback() }()

	var id, role, hostname, os, arch, agentVersion, expiresAt, status string
	err = tx.QueryRow(
		`SELECT id, role, COALESCE(hostname,''), COALESCE(os,''), COALESCE(arch,''), COALESCE(agent_version,''), expires_at, status
		 FROM enroll_requests WHERE code_hash=? AND status='pending'`,
		codeHash,
	).Scan(&id, &role, &hostname, &os, &arch, &agentVersion, &expiresAt, &status)
	if errors.Is(err, sql.ErrNoRows) {
		return models.PairingApproveResponse{}, ErrUnauthorized
	}
	if err != nil {
		return models.PairingApproveResponse{}, err
	}
	exp, parseErr := time.Parse(time.RFC3339, expiresAt)
	if parseErr != nil || time.Now().UTC().After(exp) {
		_, _ = tx.Exec(`UPDATE enroll_requests SET status='expired' WHERE id=?`, id)
		_ = tx.Commit()
		return models.PairingApproveResponse{}, ErrExpired
	}

	now := time.Now().UTC().Format(time.RFC3339)
	deviceID, _, cred, err := s.mintDevice(tx, models.Role(role), hostname, os, arch, agentVersion, now)
	if err != nil {
		return models.PairingApproveResponse{}, err
	}
	_, err = tx.Exec(
		`UPDATE enroll_requests SET status='approved', issued_credential=?, device_id=?, approved_at=? WHERE id=? AND status='pending'`,
		cred, deviceID, now, id,
	)
	if err != nil {
		return models.PairingApproveResponse{}, err
	}
	if err := tx.Commit(); err != nil {
		return models.PairingApproveResponse{}, err
	}
	return models.PairingApproveResponse{
		RequestID: id,
		Hostname:  hostname,
		Role:      models.Role(role),
		DeviceID:  deviceID,
		Status:    "approved",
	}, nil
}

func (s *Store) ListEnrollRequests() ([]models.PairingRequestSummary, error) {
	s.expireStalePairingRequests()
	rows, err := s.db.Query(`
		SELECT id, COALESCE(hostname,''), COALESCE(os,''), COALESCE(arch,''), status, created_at, expires_at
		FROM enroll_requests
		WHERE status IN ('pending', 'approved')
		ORDER BY created_at DESC
		LIMIT 50
	`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []models.PairingRequestSummary{}
	for rows.Next() {
		var item models.PairingRequestSummary
		var created, expires string
		if err := rows.Scan(&item.ID, &item.Hostname, &item.OS, &item.Arch, &item.Status, &created, &expires); err != nil {
			return nil, err
		}
		item.CreatedAt, _ = time.Parse(time.RFC3339, created)
		item.ExpiresAt, _ = time.Parse(time.RFC3339, expires)
		out = append(out, item)
	}
	return out, rows.Err()
}

func isUniqueViolation(err error) bool {
	if err == nil {
		return false
	}
	msg := strings.ToLower(err.Error())
	return strings.Contains(msg, "unique") || strings.Contains(msg, "constraint")
}
