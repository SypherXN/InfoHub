package store_test

import (
	"context"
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
