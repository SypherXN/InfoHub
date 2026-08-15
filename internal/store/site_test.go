package store_test

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/SypherXN/InfoHub/internal/store"
)

func TestSiteConfigMergesIntoAgentSettingsNotDashboard(t *testing.T) {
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

	path, err := st.SiteConfigPath()
	if err != nil {
		t.Fatal(err)
	}
	if path != filepath.Join(dir, "site.json") {
		t.Fatalf("default path %s", path)
	}
	view, err := st.SiteConfigView()
	if err != nil || view.Exists {
		t.Fatalf("expected missing site file %#v %v", view, err)
	}

	if err := st.WriteSiteObject(map[string]any{
		"home": map[string]any{"label": "Home", "latitude": 40.7128, "longitude": -74.006, "timezone": "America/New_York"},
		"work": map[string]any{"label": "Work", "latitude": 40.758, "longitude": -73.9855},
		"modules": map[string]any{
			"weather": map[string]any{"temperature_unit": "fahrenheit"},
		},
	}); err != nil {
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
	if err := st.ReportModules(enroll.HostID, models.ModuleInventory{Modules: []models.ModuleInventoryItem{
		{ID: "weather", Version: "0.1.0", Name: "Weather", UIPageID: "weather", SchemaVersion: 1},
		{ID: "commute", Version: "0.1.0", Name: "Commute", UIPageID: "commute", SchemaVersion: 1},
	}}); err != nil {
		t.Fatal(err)
	}
	if _, err := st.UpdateHostModuleConfig(enroll.HostID, models.UpdateHostModuleConfig{
		Modules: []models.ModuleConfigEntry{
			{ID: "weather", Enabled: true, Settings: map[string]any{"label": "Patio"}},
			{ID: "commute", Enabled: true},
		},
	}); err != nil {
		t.Fatal(err)
	}

	raw, err := st.GetHostModuleConfig(enroll.HostID)
	if err != nil {
		t.Fatal(err)
	}
	merged := st.ApplySiteSettings(raw)
	weather := settingsFor(merged, "weather")
	if weather["latitude"] != 40.7128 || weather["longitude"] != -74.006 {
		t.Fatalf("weather site coords missing: %#v", weather)
	}
	if weather["label"] != "Patio" {
		t.Fatalf("host settings should override site label: %#v", weather)
	}
	commute := settingsFor(merged, "commute")
	if commute["origin_latitude"] != 40.7128 || commute["destination_latitude"] != 40.758 {
		t.Fatalf("commute site coords missing: %#v", commute)
	}
	if commute["origin_label"] != "Home" || commute["destination_label"] != "Work" {
		t.Fatalf("commute labels %#v", commute)
	}

	adminWeather := settingsFor(raw, "weather")
	if _, ok := adminWeather["latitude"]; ok {
		t.Fatalf("raw admin config should not persist site coords: %#v", adminWeather)
	}

	dash, err := st.BuildDashboard(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(dash.Hosts) != 1 {
		t.Fatalf("hosts %#v", dash.Hosts)
	}
	for _, m := range dash.Hosts[0].Modules {
		if m.Settings != nil {
			t.Fatalf("dashboard must not include module settings: %#v", m)
		}
	}

	now := time.Date(2026, 8, 14, 12, 0, 0, 0, time.UTC)
	if err := st.BackupNow(now); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(dir, "backups", "site-2026-08-14.json")); err != nil {
		t.Fatalf("expected site backup: %v", err)
	}
}

func settingsFor(cfg models.HostModuleConfig, id string) map[string]any {
	for _, m := range cfg.Modules {
		if m.ID == id {
			return m.Settings
		}
	}
	return nil
}
