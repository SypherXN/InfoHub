package collector

import (
	"testing"
)

func TestParseSmartctlNVMe(t *testing.T) {
	raw := []byte(`{
		"device": {"name": "/dev/nvme0n1", "type": "nvme"},
		"model_name": "Samsung SSD 990 PRO 2TB",
		"smart_status": {"passed": true},
		"temperature": {"current": 42},
		"nvme_smart_health_information_log": {
			"percentage_used": 3,
			"available_spare": 100,
			"media_errors": 0
		}
	}`)
	row, ok := parseSmartctlJSON(raw)
	if !ok {
		t.Fatal("expected parse")
	}
	if row.Smart != "ok" || row.Health != "healthy" || row.Media != "nvme" {
		t.Fatalf("got smart=%s health=%s media=%s", row.Smart, row.Health, row.Media)
	}
	if row.Model != "Samsung SSD 990 PRO 2TB" {
		t.Fatalf("model %q", row.Model)
	}
	if row.TempC == nil || *row.TempC != 42 {
		t.Fatalf("temp %#v", row.TempC)
	}
	if row.WearPercent == nil || *row.WearPercent != 3 {
		t.Fatalf("wear %#v", row.WearPercent)
	}
	if diskRowUnhealthy(row) || diskRowWarning(row) {
		t.Fatal("healthy drive should not warn")
	}
}

func TestParseSmartctlATAFailing(t *testing.T) {
	raw := []byte(`{
		"device": {"name": "/dev/sda", "type": "sat"},
		"model_name": "WDC HDD",
		"smart_status": {"passed": false},
		"ata_smart_attributes": {
			"table": [
				{"id": 5, "name": "Reallocated_Sector_Ct", "raw": {"value": 12}},
				{"id": 197, "name": "Current_Pending_Sector", "raw": {"value": 2}},
				{"id": 194, "name": "Temperature_Celsius", "raw": {"value": 41}}
			]
		}
	}`)
	row, ok := parseSmartctlJSON(raw)
	if !ok {
		t.Fatal("expected parse")
	}
	if row.Smart != "failed" || row.Health != "unhealthy" {
		t.Fatalf("got smart=%s health=%s", row.Smart, row.Health)
	}
	if row.Reallocated == nil || *row.Reallocated != 12 {
		t.Fatalf("reallocated %#v", row.Reallocated)
	}
	if row.Pending == nil || *row.Pending != 2 {
		t.Fatalf("pending %#v", row.Pending)
	}
	if !diskRowUnhealthy(row) {
		t.Fatal("failed SMART should be unhealthy")
	}
}

func TestParseSmartctlStandby(t *testing.T) {
	raw := []byte(`{
		"smartctl": {"messages": [{"string": "Device is in STANDBY mode"}]},
		"power_mode": {"is_standby": true}
	}`)
	row, ok := parseSmartctlJSON(raw)
	if !ok {
		t.Fatal("expected parse")
	}
	if row.Smart != "standby" {
		t.Fatalf("got %s", row.Smart)
	}
	if diskRowUnhealthy(row) {
		t.Fatal("standby is not unhealthy")
	}
}

func TestDiskRowWearWarning(t *testing.T) {
	wear := 85.0
	row := diskHealthRow{Health: "healthy", Smart: "ok", WearPercent: &wear}
	if diskRowUnhealthy(row) {
		t.Fatal("85% wear is warning, not failed")
	}
	if !diskRowWarning(row) {
		t.Fatal("expected warning")
	}
	wear = 92
	row.WearPercent = &wear
	if !diskRowUnhealthy(row) {
		t.Fatal("92% wear is unhealthy")
	}
}

func TestNVMeIndexFromTempKey(t *testing.T) {
	idx, ok := nvmeIndexFromTempKey("lhm:Composite Temperature /nvme/0/temperature/0")
	if !ok || idx != 0 {
		t.Fatalf("got idx=%d ok=%v", idx, ok)
	}
	if _, ok := nvmeIndexFromTempKey("lhm:Core (Tctl/Tdie) /amdcpu/0/temperature/2"); ok {
		t.Fatal("cpu sensor is not nvme")
	}
}

func TestAttachNVMeTempsPrefersComposite(t *testing.T) {
	rows := []diskHealthRow{{
		Name: "Samsung SSD 990 PRO 2TB", Media: "nvme", Health: "healthy", Smart: "ok",
	}}
	attachNVMeTemps(rows, []tempReading{
		{Key: "lhm:Warning Temperature /nvme/0/temperature/10", Celsius: 80},
		{Key: "lhm:Composite Temperature /nvme/0/temperature/0", Celsius: 36},
		{Key: "lhm:Temperature #1 /nvme/0/temperature/1", Celsius: 45},
	})
	if rows[0].TempC == nil || *rows[0].TempC != 36 {
		t.Fatalf("got %#v", rows[0].TempC)
	}
}
