package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/SypherXN/InfoHub/internal/store"
)

func TestDownsampleHistoryKeepsEnds(t *testing.T) {
	samples := make([]models.HistorySample, 10)
	for i := range samples {
		samples[i] = models.HistorySample{
			ObservedAt: time.Unix(int64(i), 0).UTC(),
			Value:      float64(i),
		}
	}
	got := store.DownsampleHistory(samples, 4)
	if len(got) != 4 {
		t.Fatalf("len=%d want 4", len(got))
	}
	if got[0].Value != 0 || got[len(got)-1].Value != 9 {
		t.Fatalf("ends %#v", got)
	}
	unchanged := store.DownsampleHistory(samples, 20)
	if len(unchanged) != 10 {
		t.Fatalf("no-op len=%d", len(unchanged))
	}
}

func TestSlimDashboardPayloads(t *testing.T) {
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
	temps := make([]any, 0, 24)
	for i := 0; i < 24; i++ {
		temps = append(temps, map[string]any{"key": "t" + string(rune('a'+i)), "celsius": float64(i)})
	}
	curve := make([]any, 0, 40)
	for i := 0; i < 40; i++ {
		curve = append(curve, map[string]any{"equity": float64(i)})
	}
	now := time.Now().UTC()
	if err := st.IngestMetrics(enroll.HostID, models.MetricBatch{
		IdempotencyKey: "slim-1",
		Metrics:        []models.MetricPoint{{Name: "cpu.usage_percent", Value: 1, Unit: "percent", ObservedAt: now}},
		State:          map[string]any{"temperatures": temps},
	}); err != nil {
		t.Fatal(err)
	}
	if err := st.IngestModuleData(enroll.HostID, models.ModuleDataPayload{
		ModuleID: "mtalab", SchemaVersion: 1, ObservedAt: now, Quality: "ok",
		Data: map[string]any{"lanes": []any{map[string]any{"name": "live", "curve": curve}}},
	}); err != nil {
		t.Fatal(err)
	}
	dash, err := st.BuildDashboard(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(dash.Hosts) != 1 {
		t.Fatalf("hosts %#v", dash.Hosts)
	}
	state, _ := dash.Hosts[0].Latest["_state"].(map[string]any)
	gotTemps, _ := state["temperatures"].([]any)
	if len(gotTemps) != 16 {
		t.Fatalf("temps %d want 16", len(gotTemps))
	}
	view := dash.Hosts[0].ModuleData["mtalab"]
	lanes, _ := view.Data["lanes"].([]any)
	lane, _ := lanes[0].(map[string]any)
	gotCurve, _ := lane["curve"].([]any)
	if len(gotCurve) != 24 {
		t.Fatalf("curve %d want 24", len(gotCurve))
	}
}
