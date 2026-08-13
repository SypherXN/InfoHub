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
