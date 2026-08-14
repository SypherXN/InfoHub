package store_test

import (
	"encoding/json"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/SypherXN/InfoHub/internal/store"
)

func TestIngestTracksLocalAndPublicIPChanges(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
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

	first := models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu.usage_percent", Value: 1, ObservedAt: time.Now().UTC()}},
		State: map[string]any{
			"network": map[string]any{"local_ipv4": "192.168.1.10", "public_ip": "203.0.113.8"},
		},
	}
	if err := st.IngestMetrics(enroll.HostID, first); err != nil {
		t.Fatal(err)
	}

	same := models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu.usage_percent", Value: 2, ObservedAt: time.Now().UTC()}},
		State: map[string]any{
			"network": map[string]any{"local_ipv4": "192.168.1.10", "public_ip": "203.0.113.8"},
		},
	}
	if err := st.IngestMetrics(enroll.HostID, same); err != nil {
		t.Fatal(err)
	}
	if got := ipChanges(t, st, enroll.HostID); len(got) != 0 {
		t.Fatalf("same IPs should not record a change: %#v", got)
	}

	changed := models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu.usage_percent", Value: 3, ObservedAt: time.Now().UTC()}},
		State: map[string]any{
			"network": map[string]any{"local_ipv4": "192.168.1.11", "public_ip": "198.51.100.2"},
		},
	}
	if err := st.IngestMetrics(enroll.HostID, changed); err != nil {
		t.Fatal(err)
	}
	got := ipChanges(t, st, enroll.HostID)
	if got["local_ipv4"].(map[string]any)["previous"] != "192.168.1.10" || got["local_ipv4"].(map[string]any)["current"] != "192.168.1.11" {
		t.Fatalf("local %#v", got["local_ipv4"])
	}
	if got["public_ip"].(map[string]any)["previous"] != "203.0.113.8" || got["public_ip"].(map[string]any)["current"] != "198.51.100.2" {
		t.Fatalf("public %#v", got["public_ip"])
	}

	blankPublic := models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu.usage_percent", Value: 4, ObservedAt: time.Now().UTC()}},
		State: map[string]any{
			"network": map[string]any{"local_ipv4": "192.168.1.11"},
		},
	}
	if err := st.IngestMetrics(enroll.HostID, blankPublic); err != nil {
		t.Fatal(err)
	}
	kept := ipChanges(t, st, enroll.HostID)
	if kept["public_ip"].(map[string]any)["previous"] != "203.0.113.8" {
		t.Fatalf("blank public lookup should keep last change %#v", kept["public_ip"])
	}
}

func TestIngestIgnoresHamachiLocalIPChange(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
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
		Token: tok.Token, Hostname: "mgt", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	if err != nil {
		t.Fatal(err)
	}

	first := models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu.usage_percent", Value: 1, ObservedAt: time.Now().UTC()}},
		State: map[string]any{
			"network": map[string]any{"local_ipv4": "192.0.2.25"},
		},
	}
	if err := st.IngestMetrics(enroll.HostID, first); err != nil {
		t.Fatal(err)
	}
	lan := models.MetricBatch{
		Metrics: []models.MetricPoint{{Name: "cpu.usage_percent", Value: 2, ObservedAt: time.Now().UTC()}},
		State: map[string]any{
			"network": map[string]any{"local_ipv4": "192.168.1.31"},
		},
	}
	if err := st.IngestMetrics(enroll.HostID, lan); err != nil {
		t.Fatal(err)
	}
	if got := ipChanges(t, st, enroll.HostID); len(got) != 0 {
		t.Fatalf("hamachi should not count as a LAN change: %#v", got)
	}
}

func ipChanges(t *testing.T, st *store.Store, hostID string) map[string]any {
	t.Helper()
	hosts, err := st.ListHosts()
	if err != nil {
		t.Fatal(err)
	}
	if len(hosts) != 1 || hosts[0].ID != hostID {
		t.Fatalf("hosts %#v", hosts)
	}
	state, _ := hosts[0].Latest["_state"].(map[string]any)
	net, _ := state["network"].(map[string]any)
	raw, _ := net["ip_changes"]
	if raw == nil {
		return map[string]any{}
	}
	b, _ := json.Marshal(raw)
	var out map[string]any
	if err := json.Unmarshal(b, &out); err != nil {
		t.Fatal(err)
	}
	return out
}
