package store

import (
	"context"
	"database/sql"
	"database/sql/driver"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/SypherXN/InfoHub/internal/auth"
	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/google/uuid"
	_ "modernc.org/sqlite"
)

var ErrNotFound = errors.New("not found")
var ErrUnauthorized = errors.New("unauthorized")
var ErrConflict = errors.New("conflict")
var ErrExpired = errors.New("expired")
var ErrTooMany = errors.New("too many")

const (
	pairingTTL            = 10 * time.Minute
	maxPendingPairing     = 25
	pairingCodeAttempts   = 20
	pairingPollIntervalS  = 2
	defaultModuleInterval = 5 * time.Minute
	retentionBatchSize    = 5000
	sqliteBusyTimeoutMs   = 5000
)

func moduleStaleAfter(hostStale time.Duration, intervalSec int) time.Duration {
	interval := time.Duration(intervalSec) * time.Second
	if interval <= 0 {
		interval = defaultModuleInterval
	}
	return interval + hostStale
}

type Store struct {
	db         *sql.DB
	dataDir    string
	staleAfter time.Duration
}

type Device struct {
	ID           string
	HostID       string
	Role         models.Role
	Hostname     string
	OS           string
	Arch         string
	AgentVersion string
}

func Open(dataDir string, staleAfter time.Duration, migrationSQL string) (*Store, error) {
	if err := os.MkdirAll(dataDir, 0o755); err != nil {
		return nil, err
	}
	dbPath := filepath.Join(dataDir, "infohub.db")
	db, err := sql.Open("sqlite", fmt.Sprintf("%s?_pragma=busy_timeout(%d)&_pragma=foreign_keys(ON)", dbPath, sqliteBusyTimeoutMs))
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(4)
	db.SetMaxIdleConns(4)
	if _, err := db.Exec(`PRAGMA journal_mode=WAL`); err != nil {
		_ = db.Close()
		return nil, err
	}
	s := &Store{db: db, dataDir: dataDir, staleAfter: staleAfter}
	if err := s.migrate(migrationSQL); err != nil {
		_ = db.Close()
		return nil, err
	}
	return s, nil
}

func (s *Store) Close() error {
	return s.db.Close()
}

func (s *Store) DB() *sql.DB { return s.db }

func (s *Store) migrate(sqlText string) error {
	_, err := s.db.Exec(sqlText)
	return err
}

func (s *Store) EnsureAdminToken(token string) error {
	hash := auth.HashToken(token)
	var existing string
	err := s.db.QueryRow(`SELECT id FROM admin_tokens WHERE revoked_at IS NULL LIMIT 1`).Scan(&existing)
	if err == nil {
		_, err = s.db.Exec(`UPDATE admin_tokens SET credential_hash=? WHERE id=?`, hash, existing)
		return err
	}
	if !errors.Is(err, sql.ErrNoRows) {
		return err
	}
	_, err = s.db.Exec(
		`INSERT INTO admin_tokens(id, credential_hash, label, created_at) VALUES (?,?,?,?)`,
		uuid.NewString(), hash, "bootstrap", time.Now().UTC().Format(time.RFC3339),
	)
	return err
}

func (s *Store) Authenticate(token string) (*Device, error) {
	hash := auth.HashToken(token)
	var d Device
	var hostID sql.NullString
	err := s.db.QueryRow(`
		SELECT id, COALESCE(host_id,''), role, COALESCE(hostname,''), COALESCE(os,''), COALESCE(arch,''), COALESCE(agent_version,'')
		FROM devices WHERE credential_hash=? AND revoked_at IS NULL
	`, hash).Scan(&d.ID, &hostID, &d.Role, &d.Hostname, &d.OS, &d.Arch, &d.AgentVersion)
	if err == nil {
		d.HostID = hostID.String
		return &d, nil
	}
	if !errors.Is(err, sql.ErrNoRows) {
		return nil, err
	}
	var adminID string
	err = s.db.QueryRow(`SELECT id FROM admin_tokens WHERE credential_hash=? AND revoked_at IS NULL`, hash).Scan(&adminID)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrUnauthorized
	}
	if err != nil {
		return nil, err
	}
	return &Device{ID: adminID, Role: models.RoleAdmin}, nil
}

func (s *Store) CreateEnrollmentToken(role models.Role, label string, ttl time.Duration) (models.EnrollmentToken, error) {
	if role == "" {
		role = models.RoleAgent
	}
	token, err := auth.NewToken("enroll")
	if err != nil {
		return models.EnrollmentToken{}, err
	}
	expires := time.Now().UTC().Add(ttl)
	_, err = s.db.Exec(
		`INSERT INTO enrollment_tokens(token_hash, role, label, expires_at, created_at) VALUES (?,?,?,?,?)`,
		auth.HashToken(token), role, label, expires.Format(time.RFC3339), time.Now().UTC().Format(time.RFC3339),
	)
	if err != nil {
		return models.EnrollmentToken{}, err
	}
	return models.EnrollmentToken{Token: token, Role: role, ExpiresAt: expires, Label: label}, nil
}

func (s *Store) Enroll(req models.EnrollRequest) (models.EnrollResponse, error) {
	if req.Role != models.RoleAgent && req.Role != models.RoleKiosk {
		return models.EnrollResponse{}, fmt.Errorf("%w: invalid role", ErrUnauthorized)
	}
	hash := auth.HashToken(req.Token)
	nowTime := time.Now().UTC()
	now := nowTime.Format(time.RFC3339)

	tx, err := s.db.Begin()
	if err != nil {
		return models.EnrollResponse{}, err
	}
	defer func() { _ = tx.Rollback() }()

	res, err := tx.Exec(
		`UPDATE enrollment_tokens SET used_at=? WHERE token_hash=? AND role=? AND used_at IS NULL`,
		now, hash, req.Role,
	)
	if err != nil {
		return models.EnrollResponse{}, err
	}
	n, err := res.RowsAffected()
	if err != nil {
		return models.EnrollResponse{}, err
	}
	if n == 0 {
		return models.EnrollResponse{}, ErrUnauthorized
	}

	var expiresAt string
	if err := tx.QueryRow(`SELECT expires_at FROM enrollment_tokens WHERE token_hash=?`, hash).Scan(&expiresAt); err != nil {
		return models.EnrollResponse{}, err
	}
	exp, err := time.Parse(time.RFC3339, expiresAt)
	if err != nil || nowTime.After(exp) {
		return models.EnrollResponse{}, ErrUnauthorized
	}

	deviceID, hostID, cred, err := s.mintDevice(tx, req.Role, req.Hostname, req.OS, req.Arch, req.AgentVersion, now)
	if err != nil {
		return models.EnrollResponse{}, err
	}
	if err := tx.Commit(); err != nil {
		return models.EnrollResponse{}, err
	}
	return models.EnrollResponse{DeviceID: deviceID, HostID: hostID, Credential: cred, Role: req.Role}, nil
}

func (s *Store) mintDevice(tx *sql.Tx, role models.Role, hostname, os, arch, agentVersion, now string) (deviceID, hostID, cred string, err error) {
	cred, err = auth.NewToken(string(role))
	if err != nil {
		return "", "", "", err
	}
	deviceID = uuid.NewString()
	if role == models.RoleAgent {
		hostID = uuid.NewString()
		_, err = tx.Exec(`INSERT INTO hosts(id, hostname, os, arch, agent_version, created_at, last_seen_at) VALUES (?,?,?,?,?,?,?)`,
			hostID, hostname, os, arch, agentVersion, now, now)
		if err != nil {
			return "", "", "", err
		}
		_, err = tx.Exec(`INSERT INTO host_config_revision(host_id, revision, updated_at) VALUES (?,1,?)`, hostID, now)
		if err != nil {
			return "", "", "", err
		}
	}
	_, err = tx.Exec(`INSERT INTO devices(id, host_id, role, credential_hash, hostname, os, arch, agent_version, created_at, last_seen_at)
		VALUES (?,?,?,?,?,?,?,?,?,?)`,
		deviceID, nullIfEmpty(hostID), role, auth.HashToken(cred), hostname, os, arch, agentVersion, now, now)
	if err != nil {
		return "", "", "", err
	}
	return deviceID, hostID, cred, nil
}

func (s *Store) TouchDevice(deviceID, hostID, agentVersion string) error {
	now := time.Now().UTC().Format(time.RFC3339)
	_, err := s.db.Exec(`UPDATE devices SET last_seen_at=?, agent_version=COALESCE(NULLIF(?,''), agent_version) WHERE id=?`, now, agentVersion, deviceID)
	if err != nil {
		return err
	}
	if hostID != "" {
		_, err = s.db.Exec(`UPDATE hosts SET last_seen_at=?, agent_version=COALESCE(NULLIF(?,''), agent_version) WHERE id=?`, now, agentVersion, hostID)
	}
	return err
}

func (s *Store) Heartbeat(hostID string, hb models.Heartbeat) error {
	now := time.Now().UTC().Format(time.RFC3339)
	_, err := s.db.Exec(`UPDATE hosts SET last_seen_at=?, agent_version=?, boot_id=COALESCE(NULLIF(?,''), boot_id), last_sequence=? WHERE id=?`,
		now, hb.AgentVersion, hb.BootID, hb.Sequence, hostID)
	return err
}

func (s *Store) IngestMetrics(hostID string, batch models.MetricBatch) error {
	if batch.IdempotencyKey != "" {
		var exists int
		err := s.db.QueryRow(`SELECT 1 FROM idempotency_keys WHERE key=?`, batch.IdempotencyKey).Scan(&exists)
		if err == nil {
			return nil
		}
		if !errors.Is(err, sql.ErrNoRows) {
			return err
		}
	}

	tx, err := s.db.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()

	now := time.Now().UTC()
	nowStr := now.Format(time.RFC3339)
	if batch.IdempotencyKey != "" {
		res, err := tx.Exec(
			`INSERT INTO idempotency_keys(key, host_id, created_at) VALUES (?,?,?) ON CONFLICT(key) DO NOTHING`,
			batch.IdempotencyKey, hostID, nowStr,
		)
		if err != nil {
			return err
		}
		n, err := res.RowsAffected()
		if err != nil {
			return err
		}
		if n == 0 {
			return nil
		}
	}
	for _, m := range batch.Metrics {
		labels, _ := json.Marshal(m.Labels)
		obs := m.ObservedAt
		if obs.IsZero() {
			obs = now
		}
		obsStr := obs.UTC().Format(time.RFC3339)
		_, err = tx.Exec(`INSERT INTO metric_samples(host_id, name, value, unit, labels_json, observed_at, received_at)
			VALUES (?,?,?,?,?,?,?)`, hostID, m.Name, m.Value, m.Unit, string(labels), obsStr, nowStr)
		if err != nil {
			return err
		}
		_, err = tx.Exec(`INSERT INTO latest_metrics(host_id, name, value, unit, labels_json, observed_at)
			VALUES (?,?,?,?,?,?)
			ON CONFLICT(host_id, name) DO UPDATE SET value=excluded.value, unit=excluded.unit, labels_json=excluded.labels_json, observed_at=excluded.observed_at`,
			hostID, m.Name, m.Value, m.Unit, string(labels), obsStr)
		if err != nil {
			return err
		}
	}
	if batch.State != nil {
		var prevJSON string
		err = tx.QueryRow(`SELECT state_json FROM host_state WHERE host_id=?`, hostID).Scan(&prevJSON)
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			return err
		}
		var prev map[string]any
		if prevJSON != "" {
			_ = json.Unmarshal([]byte(prevJSON), &prev)
		}
		applyNetworkIPChanges(batch.State, prev, now)
		stateJSON, _ := json.Marshal(batch.State)
		_, err = tx.Exec(`INSERT INTO host_state(host_id, state_json, observed_at) VALUES (?,?,?)
			ON CONFLICT(host_id) DO UPDATE SET state_json=excluded.state_json, observed_at=excluded.observed_at`,
			hostID, string(stateJSON), nowStr)
		if err != nil {
			return err
		}
	}
	_, err = tx.Exec(`UPDATE hosts SET last_seen_at=? WHERE id=?`, nowStr, hostID)
	if err != nil {
		return err
	}
	return tx.Commit()
}

func (s *Store) ReportModules(hostID string, inv models.ModuleInventory) error {
	tx, err := s.db.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	now := time.Now().UTC().Format(time.RFC3339)
	_, err = tx.Exec(`DELETE FROM installed_modules WHERE host_id=?`, hostID)
	if err != nil {
		return err
	}
	for _, m := range inv.Modules {
		_, err = tx.Exec(`INSERT INTO installed_modules(host_id, module_id, version, name, ui_page_id, schema_version, description, reported_at)
			VALUES (?,?,?,?,?,?,?,?)`, hostID, m.ID, m.Version, m.Name, m.UIPageID, m.SchemaVersion, m.Description, now)
		if err != nil {
			return err
		}
		_, err = tx.Exec(`INSERT OR IGNORE INTO host_module_config(host_id, module_id, enabled) VALUES (?,?,0)`, hostID, m.ID)
		if err != nil {
			return err
		}
	}
	return tx.Commit()
}

func (s *Store) GetHostModuleConfig(hostID string) (models.HostModuleConfig, error) {
	var rev int
	err := s.db.QueryRow(`SELECT revision FROM host_config_revision WHERE host_id=?`, hostID).Scan(&rev)
	if errors.Is(err, sql.ErrNoRows) {
		return models.HostModuleConfig{}, ErrNotFound
	}
	if err != nil {
		return models.HostModuleConfig{}, err
	}
	rows, err := s.db.Query(`SELECT module_id, enabled, interval_seconds, settings_json FROM host_module_config WHERE host_id=?`, hostID)
	if err != nil {
		return models.HostModuleConfig{}, err
	}
	defer rows.Close()
	modules := []models.ModuleConfigEntry{}
	for rows.Next() {
		var e models.ModuleConfigEntry
		var enabled int
		var interval sql.NullInt64
		var settings sql.NullString
		if err := rows.Scan(&e.ID, &enabled, &interval, &settings); err != nil {
			return models.HostModuleConfig{}, err
		}
		e.Enabled = enabled == 1
		if interval.Valid {
			v := int(interval.Int64)
			e.IntervalSeconds = &v
		}
		if settings.Valid && settings.String != "" {
			_ = json.Unmarshal([]byte(settings.String), &e.Settings)
		}
		modules = append(modules, e)
	}
	installed, err := s.listInstalled(hostID)
	if err != nil {
		return models.HostModuleConfig{}, err
	}
	return models.HostModuleConfig{HostID: hostID, Revision: rev, Modules: modules, Installed: installed}, nil
}

func (s *Store) UpdateHostModuleConfig(hostID string, update models.UpdateHostModuleConfig) (models.HostModuleConfig, error) {
	installed, err := s.listInstalled(hostID)
	if err != nil {
		return models.HostModuleConfig{}, err
	}
	allowed := map[string]struct{}{}
	for _, m := range installed {
		allowed[m.ID] = struct{}{}
	}
	tx, err := s.db.Begin()
	if err != nil {
		return models.HostModuleConfig{}, err
	}
	defer func() { _ = tx.Rollback() }()

	for _, m := range update.Modules {
		if _, ok := allowed[m.ID]; !ok {
			return models.HostModuleConfig{}, fmt.Errorf("%w: module %s not installed on host", ErrConflict, m.ID)
		}
		enabled := 0
		if m.Enabled {
			enabled = 1
		}
		settings, _ := json.Marshal(m.Settings)
		var interval any
		if m.IntervalSeconds != nil {
			interval = *m.IntervalSeconds
		}
		_, err = tx.Exec(`INSERT INTO host_module_config(host_id, module_id, enabled, interval_seconds, settings_json)
			VALUES (?,?,?,?,?)
			ON CONFLICT(host_id, module_id) DO UPDATE SET enabled=excluded.enabled, interval_seconds=excluded.interval_seconds, settings_json=excluded.settings_json`,
			hostID, m.ID, enabled, interval, string(settings))
		if err != nil {
			return models.HostModuleConfig{}, err
		}
	}
	now := time.Now().UTC().Format(time.RFC3339)
	_, err = tx.Exec(`UPDATE host_config_revision SET revision=revision+1, updated_at=? WHERE host_id=?`, now, hostID)
	if err != nil {
		return models.HostModuleConfig{}, err
	}
	if err := tx.Commit(); err != nil {
		return models.HostModuleConfig{}, err
	}
	return s.GetHostModuleConfig(hostID)
}

func (s *Store) IngestModuleData(hostID string, payload models.ModuleDataPayload) error {
	now := time.Now().UTC().Format(time.RFC3339)
	dataJSON, err := json.Marshal(payload.Data)
	if err != nil {
		return err
	}
	quality := payload.Quality
	if quality == "" {
		quality = "ok"
	}
	obs := payload.ObservedAt
	if obs.IsZero() {
		obs = time.Now().UTC()
	}
	payload.ObservedAt = obs
	_, err = s.db.Exec(`INSERT INTO module_data(host_id, module_id, schema_version, data_json, quality, error, observed_at, received_at)
		VALUES (?,?,?,?,?,?,?,?)
		ON CONFLICT(host_id, module_id) DO UPDATE SET schema_version=excluded.schema_version, data_json=excluded.data_json,
			quality=excluded.quality, error=excluded.error, observed_at=excluded.observed_at, received_at=excluded.received_at`,
		hostID, payload.ModuleID, payload.SchemaVersion, string(dataJSON), quality, payload.Error, obs.UTC().Format(time.RFC3339), now)
	if err != nil {
		return err
	}
	if metrics := metricsFromModule(payload); len(metrics) > 0 {
		return s.IngestMetrics(hostID, models.MetricBatch{Metrics: metrics})
	}
	return nil
}

func (s *Store) RevokeDevice(deviceID string) error {
	now := time.Now().UTC().Format(time.RFC3339)
	res, err := s.db.Exec(`UPDATE devices SET revoked_at=? WHERE id=? AND revoked_at IS NULL`, now, deviceID)
	if err != nil {
		return err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}

func (s *Store) History(hostID, metric string, since time.Time) (models.HistoryResponse, error) {
	rows, err := s.db.Query(`SELECT observed_at, value FROM metric_samples WHERE host_id=? AND name=? AND observed_at>=? ORDER BY observed_at ASC`,
		hostID, metric, since.UTC().Format(time.RFC3339))
	if err != nil {
		return models.HistoryResponse{}, err
	}
	defer rows.Close()
	resp := models.HistoryResponse{HostID: hostID, Metric: metric, Samples: []models.HistorySample{}}
	for rows.Next() {
		var obsStr string
		var value float64
		if err := rows.Scan(&obsStr, &value); err != nil {
			return models.HistoryResponse{}, err
		}
		obs, _ := time.Parse(time.RFC3339, obsStr)
		resp.Samples = append(resp.Samples, models.HistorySample{ObservedAt: obs, Value: value})
	}
	return resp, nil
}

func (s *Store) Retain(olderThan time.Duration) (int64, error) {
	return s.RetainContext(context.Background(), olderThan)
}

// RetainContext prunes expired rows in bounded batches and then checkpoints the
// WAL. Cancelling ctx stops between (and interrupts within) batches.
func (s *Store) RetainContext(ctx context.Context, olderThan time.Duration) (int64, error) {
	cutoff := time.Now().UTC().Add(-olderThan).Format(time.RFC3339)
	samples, err := s.deleteBatched(
		ctx,
		`DELETE FROM metric_samples WHERE id IN (SELECT id FROM metric_samples WHERE observed_at < ? LIMIT ?)`,
		cutoff, retentionBatchSize,
	)
	if err != nil {
		return samples, err
	}
	if _, err := s.deleteBatched(
		ctx,
		`DELETE FROM idempotency_keys WHERE rowid IN (SELECT rowid FROM idempotency_keys WHERE created_at < ? LIMIT ?)`,
		cutoff, retentionBatchSize,
	); err != nil {
		return samples, err
	}
	if err := s.checkpointWAL(ctx); err != nil {
		return samples, fmt.Errorf("wal checkpoint: %w", err)
	}
	return samples, nil
}

// restoreBusyTimeoutSQL resets a connection's busy_timeout to the pool default.
// It is a variable only so tests can force a restore failure.
var restoreBusyTimeoutSQL = fmt.Sprintf(`PRAGMA busy_timeout=%d`, sqliteBusyTimeoutMs)

func (s *Store) checkpointWAL(ctx context.Context) error {
	conn, err := s.db.Conn(ctx)
	if err != nil {
		return err
	}
	defer conn.Close()
	return checkpointConn(ctx, conn)
}

// checkpointConn runs a PASSIVE then a non-blocking TRUNCATE checkpoint on conn.
// TRUNCATE runs with busy_timeout=0 so it never holds the writer lock waiting on
// readers; if it is busy the next retention cycle retries. The pool-default
// busy_timeout is always restored; if that fails for any reason the connection
// is discarded rather than returned to the pool with busy_timeout=0.
func checkpointConn(ctx context.Context, conn *sql.Conn) error {
	var busy, logFrames, checkpointed int
	if err := conn.QueryRowContext(ctx, `PRAGMA wal_checkpoint(PASSIVE)`).Scan(&busy, &logFrames, &checkpointed); err != nil {
		return err
	}

	if _, err := conn.ExecContext(ctx, `PRAGMA busy_timeout=0`); err != nil {
		// State of the pragma is unknown if the call was interrupted; make sure.
		restoreBusyTimeoutOrDiscard(conn)
		return err
	}
	defer restoreBusyTimeoutOrDiscard(conn)

	if err := conn.QueryRowContext(ctx, `PRAGMA wal_checkpoint(TRUNCATE)`).Scan(&busy, &logFrames, &checkpointed); err != nil {
		return err
	}
	if busy != 0 {
		slog.Warn("wal checkpoint busy, will retry next retention cycle", "log_frames", logFrames, "checkpointed", checkpointed)
	}
	return nil
}

// restoreBusyTimeoutOrDiscard uses a fresh context so it still runs after the
// caller's context was cancelled. On any failure the underlying driver
// connection is marked bad so database/sql drops it on Close.
func restoreBusyTimeoutOrDiscard(conn *sql.Conn) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if _, err := conn.ExecContext(ctx, restoreBusyTimeoutSQL); err != nil {
		slog.Warn("restore sqlite busy_timeout after wal checkpoint failed; discarding connection", "err", err)
		_ = conn.Raw(func(any) error { return driver.ErrBadConn })
	}
}

func (s *Store) deleteBatched(ctx context.Context, query, cutoff string, batchSize int) (int64, error) {
	var total int64
	for {
		if err := ctx.Err(); err != nil {
			return total, err
		}
		res, err := s.db.ExecContext(ctx, query, cutoff, batchSize)
		if err != nil {
			return total, err
		}
		n, err := res.RowsAffected()
		if err != nil {
			return total, err
		}
		total += n
		if n < int64(batchSize) {
			break
		}
	}
	return total, nil
}

func (s *Store) BuildDashboard(ctx context.Context) (models.Dashboard, error) {
	_ = ctx
	hosts, err := s.ListHosts()
	if err != nil {
		return models.Dashboard{}, err
	}
	pages := []models.DashboardPage{
		{ID: "overview", Kind: "core", Title: "Overview", UIPageID: "overview"},
		{ID: "system", Kind: "core", Title: "System", UIPageID: "system"},
	}
	seenModules := map[string]models.ModuleInventoryItem{}
	for _, h := range hosts {
		for _, inst := range mustInstalled(s, h.ID) {
			cfgEnabled := false
			for _, c := range h.Modules {
				if c.ID == inst.ID && c.Enabled {
					cfgEnabled = true
					break
				}
			}
			if cfgEnabled {
				seenModules[inst.ID] = inst
			}
		}
	}
	for _, m := range seenModules {
		pages = append(pages, models.DashboardPage{
			ID:       "module:" + m.ID,
			Kind:     "module",
			Title:    m.Name,
			ModuleID: m.ID,
			UIPageID: m.UIPageID,
		})
	}
	if _, hasAmp := seenModules["amp"]; hasAmp {
		if _, hasPlayit := seenModules["playit"]; hasPlayit {
			pages = append(pages, models.DashboardPage{
				ID:       "amp-playit",
				Kind:     "core",
				Title:    "Game Access",
				UIPageID: "amp-playit",
			})
		}
	}
	pages = append(pages, models.DashboardPage{ID: "settings", Kind: "core", Title: "Settings", UIPageID: "settings"})

	return models.Dashboard{
		GeneratedAt: time.Now().UTC(),
		Hosts:       hosts,
		Pages:       pages,
		Backup:      s.BackupStatus(time.Now().UTC()),
	}, nil
}

func (s *Store) ListHosts() ([]models.HostSummary, error) {
	rows, err := s.db.Query(`SELECT id, hostname, COALESCE(os,''), COALESCE(arch,''), COALESCE(agent_version,''), COALESCE(last_seen_at,'') FROM hosts ORDER BY hostname`)
	if err != nil {
		return nil, err
	}
	type row struct {
		id, hostname, os, arch, agentVersion, lastSeen string
	}
	var raw []row
	for rows.Next() {
		var r row
		if err := rows.Scan(&r.id, &r.hostname, &r.os, &r.arch, &r.agentVersion, &r.lastSeen); err != nil {
			rows.Close()
			return nil, err
		}
		raw = append(raw, r)
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return nil, err
	}

	var out []models.HostSummary
	now := time.Now().UTC()
	for _, r := range raw {
		h := models.HostSummary{
			ID: r.id, Hostname: r.hostname, OS: r.os, Arch: r.arch, AgentVersion: r.agentVersion,
		}
		if r.lastSeen != "" {
			h.LastSeenAt, _ = time.Parse(time.RFC3339, r.lastSeen)
		}
		h.Stale = h.LastSeenAt.IsZero() || now.Sub(h.LastSeenAt) > s.staleAfter
		h.Latest, _ = s.latestMap(h.ID)
		cfg, err := s.GetHostModuleConfig(h.ID)
		if err == nil {
			h.Modules = publicModuleEntries(cfg.Modules)
		}
		h.ModuleData, _ = s.moduleDataMap(h.ID)
		out = append(out, h)
	}
	if out == nil {
		out = []models.HostSummary{}
	}
	return out, nil
}

func (s *Store) latestMap(hostID string) (map[string]any, error) {
	rows, err := s.db.Query(`SELECT name, value, COALESCE(unit,''), observed_at FROM latest_metrics WHERE host_id=?`, hostID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]any{}
	for rows.Next() {
		var name, unit, obs string
		var value float64
		if err := rows.Scan(&name, &value, &unit, &obs); err != nil {
			return nil, err
		}
		out[name] = map[string]any{"value": value, "unit": unit, "observed_at": obs}
	}
	var stateJSON string
	var stateObs string
	err = s.db.QueryRow(`SELECT state_json, observed_at FROM host_state WHERE host_id=?`, hostID).Scan(&stateJSON, &stateObs)
	if err == nil {
		var state map[string]any
		_ = json.Unmarshal([]byte(stateJSON), &state)
		slimHostState(state)
		out["_state"] = state
		out["_state_observed_at"] = stateObs
	}
	return out, nil
}

func (s *Store) moduleIntervals(hostID string) map[string]int {
	out := map[string]int{}
	rows, err := s.db.Query(`SELECT module_id, interval_seconds FROM host_module_config WHERE host_id=?`, hostID)
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var id string
		var interval sql.NullInt64
		if err := rows.Scan(&id, &interval); err != nil {
			return out
		}
		if interval.Valid && interval.Int64 > 0 {
			out[id] = int(interval.Int64)
		}
	}
	return out
}

func (s *Store) moduleDataMap(hostID string) (map[string]models.ModuleDataView, error) {
	intervals := s.moduleIntervals(hostID)
	rows, err := s.db.Query(`SELECT module_id, schema_version, data_json, quality, COALESCE(error,''), observed_at FROM module_data WHERE host_id=?`, hostID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]models.ModuleDataView{}
	now := time.Now().UTC()
	for rows.Next() {
		var id, dataJSON, quality, errText, obs string
		var schemaVersion int
		if err := rows.Scan(&id, &schemaVersion, &dataJSON, &quality, &errText, &obs); err != nil {
			return nil, err
		}
		var data map[string]any
		_ = json.Unmarshal([]byte(dataJSON), &data)
		slimModulePayload(id, data)
		t, _ := time.Parse(time.RFC3339, obs)
		out[id] = models.ModuleDataView{
			SchemaVersion: schemaVersion,
			Data:          data,
			Quality:       quality,
			Error:         errText,
			ObservedAt:    t,
			Stale:         now.Sub(t) > moduleStaleAfter(s.staleAfter, intervals[id]),
		}
	}
	return out, nil
}

func (s *Store) listInstalled(hostID string) ([]models.ModuleInventoryItem, error) {
	rows, err := s.db.Query(`SELECT module_id, version, name, ui_page_id, schema_version, COALESCE(description,'') FROM installed_modules WHERE host_id=?`, hostID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []models.ModuleInventoryItem
	for rows.Next() {
		var m models.ModuleInventoryItem
		if err := rows.Scan(&m.ID, &m.Version, &m.Name, &m.UIPageID, &m.SchemaVersion, &m.Description); err != nil {
			return nil, err
		}
		out = append(out, m)
	}
	if out == nil {
		out = []models.ModuleInventoryItem{}
	}
	return out, nil
}

func mustInstalled(s *Store, hostID string) []models.ModuleInventoryItem {
	items, _ := s.listInstalled(hostID)
	return items
}

func nullIfEmpty(s string) any {
	if s == "" {
		return nil
	}
	return s
}

func (s *Store) Ready(ctx context.Context) error {
	return s.db.PingContext(ctx)
}

func NormalizeMetricName(name string) string {
	return strings.ToLower(strings.TrimSpace(name))
}
