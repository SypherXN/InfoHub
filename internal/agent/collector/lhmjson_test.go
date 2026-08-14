package collector

import (
	"strings"
	"testing"
)

func TestParseLHMTempsJSON(t *testing.T) {
	raw := []byte(`{
		"Text": "MT-Desktop",
		"Children": [
			{
				"Text": "AMD Ryzen 9 9950X3D",
				"Children": [
					{
						"Text": "Temperatures",
						"Children": [
							{
								"Text": "Core (Tctl/Tdie)",
								"Type": "Temperature",
								"Value": "58.1 °C",
								"SensorId": "/amdcpu/0/temperature/0"
							},
							{
								"Text": "CPU Package",
								"Type": "Temperature",
								"Value": 57.4,
								"SensorId": "/amdcpu/0/temperature/2"
							},
							{
								"Text": "Empty",
								"Type": "Temperature",
								"Value": "-"
							}
						]
					}
				]
			}
		]
	}`)
	got := parseLHMTempsJSON(raw)
	if len(got) != 2 {
		t.Fatalf("got %d readings: %+v", len(got), got)
	}
	if got[0].Celsius < 58 || got[0].Celsius > 59 {
		t.Fatalf("tctl = %v", got[0].Celsius)
	}
	if !isCPUTempKey(got[0].Key) {
		t.Fatalf("expected CPU key %q", got[0].Key)
	}
	if got[1].Celsius < 57 || got[1].Celsius > 58 {
		t.Fatalf("package = %v", got[1].Celsius)
	}
}

func TestParseLHMTempsJSONInvalid(t *testing.T) {
	if parseLHMTempsJSON([]byte(`not json`)) != nil {
		t.Fatal("expected nil")
	}
}

func TestParseLHMJSONGPULoad(t *testing.T) {
	raw := []byte(`{
		"Text": "MT-Desktop",
		"Children": [
			{
				"Text": "NVIDIA GeForce RTX 4070",
				"Children": [
					{
						"Text": "Load",
						"Children": [
							{
								"Text": "GPU Core",
								"Type": "Load",
								"Value": "22.0 %",
								"SensorId": "/gpu-nvidia/0/load/0"
							},
							{
								"Text": "GPU Memory Controller",
								"Type": "Load",
								"Value": "4.0 %",
								"SensorId": "/gpu-nvidia/0/load/1"
							},
							{
								"Text": "GPU Memory",
								"Type": "Load",
								"Value": 18.5,
								"SensorId": "/gpu-nvidia/0/load/3"
							}
						]
					}
				]
			},
			{
				"Text": "AMD Radeon Graphics",
				"Children": [
					{
						"Text": "Load",
						"Children": [
							{
								"Text": "GPU Core",
								"Type": "Load",
								"Value": "3.0 %",
								"SensorId": "/gpu-amd/0/load/0"
							}
						]
					}
				]
			}
		]
	}`)
	got := parseLHMJSON(raw)
	picked, ok := pickGPUUsage(got.loads)
	if !ok {
		t.Fatalf("loads=%+v", got.loads)
	}
	if picked.Percent != 22 || !strings.Contains(picked.Key, "/gpu-nvidia/") {
		t.Fatalf("picked %+v", picked)
	}
}
