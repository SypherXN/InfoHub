package store

import (
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

func TestMetricsFromSpeedtest(t *testing.T) {
	now := time.Date(2026, 8, 13, 19, 0, 0, 0, time.UTC)
	got := metricsFromModule(models.ModuleDataPayload{
		ModuleID:   "speedtest",
		ObservedAt: now,
		Data: map[string]any{
			"result": map[string]any{
				"provider":      "ookla",
				"download_mbps": 950.35,
				"upload_mbps":   947.72,
				"ping_ms":       3.374,
			},
		},
	})
	if len(got) != 3 {
		t.Fatalf("got %d metrics: %+v", len(got), got)
	}
	if got[0].Name != "speedtest.download_mbps" || got[0].Value != 950.35 {
		t.Fatalf("download %+v", got[0])
	}
	if got[1].Name != "speedtest.upload_mbps" || got[1].Value != 947.72 {
		t.Fatalf("upload %+v", got[1])
	}
	if got[2].Name != "speedtest.ping_ms" {
		t.Fatalf("ping %+v", got[2])
	}
}

func TestMetricsFromSpeedtestDownloadOnly(t *testing.T) {
	got := metricsFromModule(models.ModuleDataPayload{
		ModuleID: "speedtest",
		Data: map[string]any{
			"result": map[string]any{
				"provider":      "download",
				"download_mbps": 37.71,
				"upload_mbps":   nil,
			},
		},
	})
	if len(got) != 1 || got[0].Name != "speedtest.download_mbps" {
		t.Fatalf("got %+v", got)
	}
}

func TestMetricsFromKestrel(t *testing.T) {
	now := time.Date(2026, 9, 23, 5, 15, 0, 0, time.UTC)
	got := metricsFromModule(models.ModuleDataPayload{
		ModuleID:   "kestrel",
		ObservedAt: now,
		Data: map[string]any{
			"decode_tps": 124.5,
			"gpu": map[string]any{
				"util_percent": 98.0,
				"mem_used_mib": 30899.0,
				"temp_c":       68.0,
				"power_w":      405.0,
			},
		},
	})
	want := map[string]float64{
		"kestrel.decode_tps":       124.5,
		"kestrel.gpu_util_percent": 98,
		"kestrel.vram_mib":         30899,
		"kestrel.gpu_temp_c":       68,
		"kestrel.power_w":          405,
	}
	if len(got) != len(want) {
		t.Fatalf("got %d metrics: %+v", len(got), got)
	}
	for _, m := range got {
		if want[m.Name] != m.Value {
			t.Fatalf("%s=%v want %v", m.Name, m.Value, want[m.Name])
		}
	}
}

func TestMetricsFromDesk(t *testing.T) {
	now := time.Date(2026, 10, 4, 8, 0, 0, 0, time.UTC)
	got := metricsFromModule(models.ModuleDataPayload{
		ModuleID:   "desk",
		ObservedAt: now,
		Data: map[string]any{
			"opencode": map[string]any{
				"up": true,
				"sessions": map[string]any{"open": 2.0, "busy": 1.0},
			},
			"openchamber":            map[string]any{"up": true},
			"chrome_remote_desktop":  map[string]any{"state": "online"},
			"ninfer":                 map[string]any{"up": true, "loaded": false},
		},
	})
	want := map[string]float64{
		"desk.opencode_up":     1,
		"desk.openchamber_up":  1,
		"desk.ninfer_up":       1,
		"desk.ninfer_loaded":   0,
		"desk.crd_up":          1,
		"desk.opencode_open":   2,
		"desk.opencode_busy":   1,
	}
	if len(got) != len(want) {
		t.Fatalf("got %d metrics: %+v", len(got), got)
	}
	for _, m := range got {
		if want[m.Name] != m.Value {
			t.Fatalf("%s=%v want %v", m.Name, m.Value, want[m.Name])
		}
	}
}

func TestMetricsFromOtherModule(t *testing.T) {
	got := metricsFromModule(models.ModuleDataPayload{
		ModuleID: "weather",
		Data:     map[string]any{"result": map[string]any{"download_mbps": 1.0}},
	})
	if len(got) != 0 {
		t.Fatalf("expected none, got %+v", got)
	}
}

func TestMetricsFromCyberpower(t *testing.T) {
	now := time.Date(2026, 8, 14, 18, 0, 0, 0, time.UTC)
	got := metricsFromModule(models.ModuleDataPayload{
		ModuleID:   "cyberpower",
		ObservedAt: now,
		Data: map[string]any{
			"battery": map[string]any{
				"capacity_percent": 100.0,
				"runtime_minutes":  24.0,
			},
			"output": map[string]any{
				"load_percent": 32.0,
				"watts":        294.0,
				"voltage":      121.0,
			},
		},
	})
	want := map[string]float64{
		"cyberpower.battery_percent": 100,
		"cyberpower.load_percent":    32,
		"cyberpower.watts":           294,
		"cyberpower.output_voltage":  121,
		"cyberpower.runtime_minutes": 24,
	}
	if len(got) != len(want) {
		t.Fatalf("got %d metrics: %+v", len(got), got)
	}
	for _, m := range got {
		if want[m.Name] != m.Value {
			t.Fatalf("%s=%v want %v", m.Name, m.Value, want[m.Name])
		}
	}
}
