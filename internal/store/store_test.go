package store_test

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/SypherXN/InfoHub/internal/store"
)

func TestEnrollIngestDashboardRetention(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	st, err := store.Open(dir, 2*time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	if err := st.EnsureAdminToken("admin-secret"); err != nil {
		t.Fatal(err)
	}

	tok, err := st.CreateEnrollmentToken(models.RoleAgent, "test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	enroll, err := st.Enroll(models.EnrollRequest{
		Token: tok.Token, Hostname: "box1", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	if err != nil {
		t.Fatal(err)
	}
	dev, err := st.Authenticate(enroll.Credential)
	if err != nil || dev.HostID == "" {
		t.Fatalf("auth: %#v %v", dev, err)
	}

	now := time.Now().UTC()
	err = st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "k1",
		Metrics: []models.MetricPoint{
			{Name: "cpu.usage_percent", Value: 12.5, Unit: "percent", ObservedAt: now},
		},
		State: map[string]any{"hostname": "box1"},
	})
	if err != nil {
		t.Fatal(err)
	}
	// Duplicate idempotency key should no-op.
	if err := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "k1",
		Metrics:        []models.MetricPoint{{Name: "cpu.usage_percent", Value: 99, ObservedAt: now}},
	}); err != nil {
		t.Fatal(err)
	}

	if err := st.ReportModules(enroll.HostID, models.ModuleInventory{Modules: []models.ModuleInventoryItem{{
		ID: "fixture", Version: "0.1.0", Name: "Fixture", UIPageID: "fixture", SchemaVersion: 1,
	}}}); err != nil {
		t.Fatal(err)
	}
	if err := st.IngestModuleData(enroll.HostID, models.ModuleDataPayload{
		ModuleID: "speedtest", SchemaVersion: 1, ObservedAt: now,
		Quality: "ok",
		Data: map[string]any{
			"result": map[string]any{"provider": "download", "download_mbps": 42.5},
		},
	}); err != nil {
		t.Fatal(err)
	}
	hist, err := st.History(enroll.HostID, "speedtest.download_mbps", now.Add(-time.Hour))
	if err != nil {
		t.Fatal(err)
	}
	if len(hist.Samples) != 1 || hist.Samples[0].Value != 42.5 {
		t.Fatalf("speedtest history %#v", hist.Samples)
	}
	cfg, err := st.UpdateHostModuleConfig(enroll.HostID, models.UpdateHostModuleConfig{
		Modules: []models.ModuleConfigEntry{{ID: "fixture", Enabled: true}},
	})
	if err != nil {
		t.Fatal(err)
	}
	if cfg.Revision < 2 || !cfg.Modules[0].Enabled {
		t.Fatalf("unexpected cfg %#v", cfg)
	}
	// Cannot enable unknown module
	if _, err := st.UpdateHostModuleConfig(enroll.HostID, models.UpdateHostModuleConfig{
		Modules: []models.ModuleConfigEntry{{ID: "nope", Enabled: true}},
	}); err == nil {
		t.Fatal("expected conflict")
	}

	dash, err := st.BuildDashboard(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	foundModulePage := false
	for _, p := range dash.Pages {
		if p.ModuleID == "fixture" && p.UIPageID == "fixture" {
			foundModulePage = true
		}
	}
	if !foundModulePage {
		t.Fatalf("expected fixture page in %#v", dash.Pages)
	}
	if len(dash.Hosts) != 1 || dash.Hosts[0].Latest["cpu.usage_percent"] == nil {
		t.Fatalf("unexpected hosts %#v", dash.Hosts)
	}

	n, err := st.Retain(-time.Second) // cutoff in the future deletes all samples
	if err != nil {
		t.Fatal(err)
	}
	if n < 1 {
		t.Fatalf("expected retention to delete samples, got %d", n)
	}

	admin, err := st.Authenticate("admin-secret")
	if err != nil || admin.Role != models.RoleAdmin {
		t.Fatalf("admin auth failed %#v %v", admin, err)
	}
	if err := st.RevokeDevice(enroll.DeviceID); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Authenticate(enroll.Credential); err == nil {
		t.Fatal("expected revoked")
	}
}

func TestKioskPairingFlow(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	created, err := st.CreateEnrollRequest(models.PairingCreateRequest{
		Hostname: "lenovo-tab-one", OS: "android", Arch: "arm64", AgentVersion: "pwa-0.1.0",
	}, time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	if len(created.Code) != 6 {
		t.Fatalf("code %q", created.Code)
	}

	poll, err := st.PollEnrollRequest(models.PairingPollRequest{RequestID: created.RequestID, ClaimToken: created.ClaimToken})
	if err != nil || poll.Status != "pending" || poll.Credential != "" {
		t.Fatalf("pending poll %#v %v", poll, err)
	}
	if _, err := st.PollEnrollRequest(models.PairingPollRequest{RequestID: created.RequestID, ClaimToken: "claim_wrong"}); err != store.ErrUnauthorized {
		t.Fatalf("expected unauthorized poll, got %v", err)
	}

	if _, err := st.ApproveEnrollRequest("000000"); err != store.ErrUnauthorized {
		t.Fatalf("expected unauthorized approve, got %v", err)
	}
	approved, err := st.ApproveEnrollRequest(created.Code[:3] + " " + created.Code[3:])
	if err != nil {
		t.Fatal(err)
	}
	if approved.Hostname != "lenovo-tab-one" || approved.DeviceID == "" {
		t.Fatalf("approve %#v", approved)
	}

	first, err := st.PollEnrollRequest(models.PairingPollRequest{RequestID: created.RequestID, ClaimToken: created.ClaimToken})
	if err != nil || first.Status != "approved" || first.Credential == "" || first.Role != models.RoleKiosk {
		t.Fatalf("claim poll %#v %v", first, err)
	}
	dev, err := st.Authenticate(first.Credential)
	if err != nil || dev.Role != models.RoleKiosk || dev.Hostname != "lenovo-tab-one" {
		t.Fatalf("auth %#v %v", dev, err)
	}
	second, err := st.PollEnrollRequest(models.PairingPollRequest{RequestID: created.RequestID, ClaimToken: created.ClaimToken})
	if err != nil || second.Status != "claimed" || second.Credential != "" {
		t.Fatalf("second poll %#v %v", second, err)
	}

	expired, err := st.CreateEnrollRequest(models.PairingCreateRequest{Hostname: "old-tab"}, time.Millisecond)
	if err != nil {
		t.Fatal(err)
	}
	time.Sleep(5 * time.Millisecond)
	gone, err := st.PollEnrollRequest(models.PairingPollRequest{RequestID: expired.RequestID, ClaimToken: expired.ClaimToken})
	if err != nil || gone.Status != "expired" {
		t.Fatalf("expired poll %#v %v", gone, err)
	}
}

func TestModuleDataStaleUsesCollectInterval(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), 2*time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	if err := st.EnsureAdminToken("admin-secret"); err != nil {
		t.Fatal(err)
	}
	tok, err := st.CreateEnrollmentToken(models.RoleAgent, "test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	enroll, err := st.Enroll(models.EnrollRequest{
		Token: tok.Token, Hostname: "homebot", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := st.ReportModules(enroll.HostID, models.ModuleInventory{Modules: []models.ModuleInventoryItem{{
		ID: "homebot", Version: "0.1.0", Name: "HomeBot", UIPageID: "homebot", SchemaVersion: 1,
	}}}); err != nil {
		t.Fatal(err)
	}
	interval := 300
	if _, err := st.UpdateHostModuleConfig(enroll.HostID, models.UpdateHostModuleConfig{
		Modules: []models.ModuleConfigEntry{{ID: "homebot", Enabled: true, IntervalSeconds: &interval}},
	}); err != nil {
		t.Fatal(err)
	}

	now := time.Now().UTC()
	if err := st.IngestModuleData(enroll.HostID, models.ModuleDataPayload{
		ModuleID: "homebot", SchemaVersion: 1, ObservedAt: now.Add(-3 * time.Minute), Quality: "ok", Data: map[string]any{},
	}); err != nil {
		t.Fatal(err)
	}
	dash, err := st.BuildDashboard(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	view := dash.Hosts[0].ModuleData["homebot"]
	if view.Stale {
		t.Fatalf("3-minute-old HomeBot snapshot should not be stale with a 5-minute collect interval")
	}

	if err := st.IngestModuleData(enroll.HostID, models.ModuleDataPayload{
		ModuleID: "homebot", SchemaVersion: 1, ObservedAt: now.Add(-8 * time.Minute), Quality: "ok", Data: map[string]any{},
	}); err != nil {
		t.Fatal(err)
	}
	dash, err = st.BuildDashboard(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	view = dash.Hosts[0].ModuleData["homebot"]
	if !view.Stale {
		t.Fatal("8-minute-old HomeBot snapshot should be stale (5-minute interval + 2-minute host grace)")
	}
}

func TestEnrollConcurrentSingleWinner(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	// Wrong role must fail with ErrUnauthorized without consuming the token.
	roleTok, err := st.CreateEnrollmentToken(models.RoleAgent, "role-check", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := st.Enroll(models.EnrollRequest{
		Token: roleTok.Token, Hostname: "kiosk1", Role: models.RoleKiosk,
	}); !errors.Is(err, store.ErrUnauthorized) {
		t.Fatalf("expected ErrUnauthorized for wrong role, got %v", err)
	}
	if _, err := st.Enroll(models.EnrollRequest{
		Token: roleTok.Token, Hostname: "agent1", Role: models.RoleAgent,
	}); err != nil {
		t.Fatalf("token should remain usable after wrong-role attempt: %v", err)
	}

	// Expired token must fail with ErrUnauthorized.
	expTok, err := st.CreateEnrollmentToken(models.RoleAgent, "expired", -time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := st.Enroll(models.EnrollRequest{
		Token: expTok.Token, Hostname: "late", Role: models.RoleAgent,
	}); !errors.Is(err, store.ErrUnauthorized) {
		t.Fatalf("expected ErrUnauthorized for expired token, got %v", err)
	}

	// Concurrent Enroll with a single token: exactly one goroutine wins.
	const rounds = 5
	const workers = 20
	for round := 0; round < rounds; round++ {
		tok, err := st.CreateEnrollmentToken(models.RoleAgent, fmt.Sprintf("race-%d", round), time.Hour)
		if err != nil {
			t.Fatal(err)
		}
		start := make(chan struct{})
		errs := make([]error, workers)
		resps := make([]models.EnrollResponse, workers)
		var wg sync.WaitGroup
		wg.Add(workers)
		for i := 0; i < workers; i++ {
			go func(idx int) {
				defer wg.Done()
				<-start
				resps[idx], errs[idx] = st.Enroll(models.EnrollRequest{
					Token:        tok.Token,
					Hostname:     fmt.Sprintf("box-%d-%d", round, idx),
					OS:           "linux",
					Arch:         "amd64",
					AgentVersion: "0.1.0",
					Role:         models.RoleAgent,
				})
			}(i)
		}
		close(start)
		wg.Wait()

		winners := 0
		for i, err := range errs {
			if err == nil {
				winners++
				if resps[i].DeviceID == "" || resps[i].HostID == "" || resps[i].Credential == "" {
					t.Fatalf("round %d winner %d incomplete response: %#v", round, i, resps[i])
				}
			} else if !errors.Is(err, store.ErrUnauthorized) {
				t.Fatalf("round %d worker %d unexpected err: %v", round, i, err)
			}
		}
		if winners != 1 {
			t.Fatalf("round %d expected exactly 1 winner, got %d", round, winners)
		}
	}

	var devices, hosts int
	if err := st.DB().QueryRow(`SELECT COUNT(*) FROM devices`).Scan(&devices); err != nil {
		t.Fatal(err)
	}
	if err := st.DB().QueryRow(`SELECT COUNT(*) FROM hosts`).Scan(&hosts); err != nil {
		t.Fatal(err)
	}
	// 1 from roleTok + rounds from concurrent tests.
	if devices != 1+rounds || hosts != 1+rounds {
		t.Fatalf("expected %d devices and hosts, got devices=%d hosts=%d", 1+rounds, devices, hosts)
	}
}

func TestIngestMetricsIdempotency(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	tok, err := st.CreateEnrollmentToken(models.RoleAgent, "test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	enroll, err := st.Enroll(models.EnrollRequest{
		Token: tok.Token, Hostname: "box1", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	if err != nil {
		t.Fatal(err)
	}

	now := time.Now().UTC()
	// Failed ingest (bad host FK) must roll back idempotency key so a valid retry succeeds.
	if err := st.IngestMetrics("nonexistent-host", models.MetricBatch{
		IdempotencyKey: "rollback-key",
		Metrics:        []models.MetricPoint{{Name: "cpu.usage_percent", Value: 5, ObservedAt: now}},
	}); err == nil {
		t.Fatal("expected FK error for nonexistent host")
	}
	if err := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "rollback-key",
		Metrics:        []models.MetricPoint{{Name: "cpu.usage_percent", Value: 15, ObservedAt: now}},
	}); err != nil {
		t.Fatalf("valid retry after rollback failed: %v", err)
	}
	var rollbackCount int
	var rollbackVal float64
	if err := st.DB().QueryRow(`SELECT COUNT(*) FROM metric_samples WHERE host_id=? AND name='cpu.usage_percent'`, enroll.HostID).Scan(&rollbackCount); err != nil {
		t.Fatal(err)
	}
	if err := st.DB().QueryRow(`SELECT value FROM latest_metrics WHERE host_id=? AND name='cpu.usage_percent'`, enroll.HostID).Scan(&rollbackVal); err != nil {
		t.Fatal(err)
	}
	if rollbackCount != 1 || rollbackVal != 15 {
		t.Fatalf("retry after rollback did not persist expected sample: count=%d val=%v", rollbackCount, rollbackVal)
	}

	// Sequential duplicate must be a no-op and preserve original value.
	if err := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "seq-key",
		Metrics:        []models.MetricPoint{{Name: "mem.used", Value: 42, ObservedAt: now}},
	}); err != nil {
		t.Fatal(err)
	}
	if err := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "seq-key",
		Metrics:        []models.MetricPoint{{Name: "mem.used", Value: 999, ObservedAt: now}},
	}); err != nil {
		t.Fatal(err)
	}

	// Read-only fast path: an already-committed key must return nil without acquiring the writer lock.
	lockTx, err := st.DB().Begin()
	if err != nil {
		t.Fatal(err)
	}
	if _, err := lockTx.Exec(`UPDATE hosts SET last_seen_at=last_seen_at WHERE id=?`, enroll.HostID); err != nil {
		_ = lockTx.Rollback()
		t.Fatal(err)
	}
	fastStart := time.Now()
	fastErr := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "seq-key",
		Metrics:        []models.MetricPoint{{Name: "mem.used", Value: 777, ObservedAt: now}},
	})
	fastElapsed := time.Since(fastStart)
	_ = lockTx.Rollback()
	if fastErr != nil {
		t.Fatalf("idempotency fast path failed while writer lock held: %v", fastErr)
	}
	if fastElapsed > time.Second {
		t.Fatalf("idempotency fast path unexpectedly blocked on writer lock (%v)", fastElapsed)
	}

	var seqCount int
	var latestVal float64
	if err := st.DB().QueryRow(`SELECT COUNT(*) FROM metric_samples WHERE host_id=? AND name='mem.used'`, enroll.HostID).Scan(&seqCount); err != nil {
		t.Fatal(err)
	}
	if err := st.DB().QueryRow(`SELECT value FROM latest_metrics WHERE host_id=? AND name='mem.used'`, enroll.HostID).Scan(&latestVal); err != nil {
		t.Fatal(err)
	}
	if seqCount != 1 || latestVal != 42 {
		t.Fatalf("sequential duplicate mutated state: count=%d latest=%v", seqCount, latestVal)
	}

	// Concurrent duplicates with the same IdempotencyKey: all succeed (no-op for losers), exactly 1 sample written.
	const rounds = 5
	const workers = 20
	for round := 0; round < rounds; round++ {
		key := fmt.Sprintf("conc-key-%d", round)
		metricName := fmt.Sprintf("disk.io.%d", round)
		start := make(chan struct{})
		errs := make([]error, workers)
		var wg sync.WaitGroup
		wg.Add(workers)
		for i := 0; i < workers; i++ {
			go func(idx int) {
				defer wg.Done()
				<-start
				errs[idx] = st.IngestMetrics(enroll.HostID, models.MetricBatch{
					IdempotencyKey: key,
					Metrics:        []models.MetricPoint{{Name: metricName, Value: float64(idx + 1), ObservedAt: now}},
				})
			}(i)
		}
		close(start)
		wg.Wait()

		for i, err := range errs {
			if err != nil {
				t.Fatalf("round %d worker %d err: %v", round, i, err)
			}
		}
		var count, keyCount int
		if err := st.DB().QueryRow(`SELECT COUNT(*) FROM metric_samples WHERE host_id=? AND name=?`, enroll.HostID, metricName).Scan(&count); err != nil {
			t.Fatal(err)
		}
		if err := st.DB().QueryRow(`SELECT COUNT(*) FROM idempotency_keys WHERE key=?`, key).Scan(&keyCount); err != nil {
			t.Fatal(err)
		}
		if count != 1 || keyCount != 1 {
			t.Fatalf("round %d expected 1 sample and 1 key, got samples=%d keys=%d", round, count, keyCount)
		}
	}
}

func TestRetainBatchedAndWALCheckpoint(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	st, err := store.Open(dir, time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	// Verify the migration created idx_metric_samples_observed_at and SQLite uses it.
	rows, err := st.DB().Query(`EXPLAIN QUERY PLAN SELECT id FROM metric_samples WHERE observed_at < '2026-01-01T00:00:00Z' LIMIT 5000`)
	if err != nil {
		t.Fatal(err)
	}
	var plan strings.Builder
	for rows.Next() {
		var id, parent, notused int
		var detail string
		if err := rows.Scan(&id, &parent, &notused, &detail); err != nil {
			rows.Close()
			t.Fatal(err)
		}
		plan.WriteString(detail)
		plan.WriteByte('\n')
	}
	rows.Close()
	if !strings.Contains(plan.String(), "idx_metric_samples_observed_at") {
		t.Fatalf("expected retention query to use idx_metric_samples_observed_at, plan:\n%s", plan.String())
	}

	tok, err := st.CreateEnrollmentToken(models.RoleAgent, "test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	enroll, err := st.Enroll(models.EnrollRequest{
		Token: tok.Token, Hostname: "box1", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	if err != nil {
		t.Fatal(err)
	}

	now := time.Now().UTC()
	oldStr := now.Add(-48 * time.Hour).Format(time.RFC3339)
	newStr := now.Add(-1 * time.Hour).Format(time.RFC3339)

	// Insert > retentionBatchSize (5000) old samples + 5 fresh samples + old/fresh idempotency keys.
	const oldSamples = 5200
	const newSamples = 5
	tx, err := st.DB().Begin()
	if err != nil {
		t.Fatal(err)
	}
	stmt, err := tx.Prepare(`INSERT INTO metric_samples(host_id, name, value, unit, labels_json, observed_at, received_at) VALUES (?,?,?,?,?,?,?)`)
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < oldSamples; i++ {
		if _, err := stmt.Exec(enroll.HostID, "cpu", float64(i), "%", "{}", oldStr, oldStr); err != nil {
			t.Fatal(err)
		}
	}
	for i := 0; i < newSamples; i++ {
		if _, err := stmt.Exec(enroll.HostID, "cpu", float64(i), "%", "{}", newStr, newStr); err != nil {
			t.Fatal(err)
		}
	}
	stmt.Close()
	for i := 0; i < 10; i++ {
		if _, err := tx.Exec(`INSERT INTO idempotency_keys(key, host_id, created_at) VALUES (?,?,?)`, fmt.Sprintf("old-%d", i), enroll.HostID, oldStr); err != nil {
			t.Fatal(err)
		}
	}
	for i := 0; i < 2; i++ {
		if _, err := tx.Exec(`INSERT INTO idempotency_keys(key, host_id, created_at) VALUES (?,?,?)`, fmt.Sprintf("new-%d", i), enroll.HostID, newStr); err != nil {
			t.Fatal(err)
		}
	}
	if err := tx.Commit(); err != nil {
		t.Fatal(err)
	}

	deleted, err := st.Retain(24 * time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	if deleted != oldSamples {
		t.Fatalf("expected %d deleted samples, got %d", oldSamples, deleted)
	}

	var remSamples, remKeys int
	if err := st.DB().QueryRow(`SELECT COUNT(*) FROM metric_samples`).Scan(&remSamples); err != nil {
		t.Fatal(err)
	}
	if err := st.DB().QueryRow(`SELECT COUNT(*) FROM idempotency_keys`).Scan(&remKeys); err != nil {
		t.Fatal(err)
	}
	if remSamples != newSamples || remKeys != 2 {
		t.Fatalf("expected %d samples and 2 keys remaining, got samples=%d keys=%d", newSamples, remSamples, remKeys)
	}

	// Verify WAL checkpoint truncated the WAL file.
	walPath := filepath.Join(dir, "infohub.db-wal")
	if info, err := os.Stat(walPath); err == nil && info.Size() != 0 {
		t.Fatalf("expected WAL truncated to 0 bytes after Retain, got %d bytes", info.Size())
	} else if err != nil && !os.IsNotExist(err) {
		t.Fatalf("stat wal: %v", err)
	}

	// Verify Retain does not stall on busy_timeout when an active reader pins the WAL.
	readTx, err := st.DB().Begin()
	if err != nil {
		t.Fatal(err)
	}
	var pinnedCount int
	if err := readTx.QueryRow(`SELECT COUNT(*) FROM metric_samples`).Scan(&pinnedCount); err != nil {
		_ = readTx.Rollback()
		t.Fatal(err)
	}
	if err := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu", Value: 1, ObservedAt: now}},
	}); err != nil {
		_ = readTx.Rollback()
		t.Fatal(err)
	}
	busyStart := time.Now()
	_, busyErr := st.Retain(24 * time.Hour)
	busyElapsed := time.Since(busyStart)
	// Assert while the reader is still pinned (before releasing it), then release.
	var busyTimeout int
	timeoutErr := st.DB().QueryRow(`PRAGMA busy_timeout`).Scan(&busyTimeout)
	_ = readTx.Rollback()
	if busyErr != nil {
		t.Fatalf("Retain with pinned WAL reader returned error: %v", busyErr)
	}
	if busyElapsed > time.Second {
		t.Fatalf("Retain stalled waiting on WAL checkpoint (%v)", busyElapsed)
	}
	if timeoutErr != nil {
		t.Fatal(timeoutErr)
	}
	if busyTimeout != 5000 {
		t.Fatalf("expected pooled busy_timeout 5000 after Retain, got %d", busyTimeout)
	}
	// Exact per-connection restoration is asserted in checkpoint_internal_test.go.
}
