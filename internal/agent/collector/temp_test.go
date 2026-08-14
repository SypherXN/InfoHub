package collector

import (
	"strings"
	"testing"
)

func TestIsCPUTempKey(t *testing.T) {
	cpu := []string{
		"coretemp_package_id_0",
		"k10temp",
		"lhm:/amdcpu/0/temperature/2",
		"CPU Package",
		"Core (Tctl/Tdie)",
		"cpu_thermal",
		"hwinfo:CPU (Tctl/Tdie)",
		"hwinfo:CPU CCD1 (Tdie)",
	}
	notCPU := []string{
		`ACPI\ThermalZone\TZ10_0`,
		`ACPI\\ThermalZone\\TZ00_0`,
		"nvme_composite",
		"wifi_temp",
		"ACPI ThermalZone TZ10",
		"lhm:GPU Core /gpu-nvidia/0/temperature/0",
		"lhm:GPU VR SoC /gpu-amd/0/temperature/4",
	}
	for _, k := range cpu {
		if !isCPUTempKey(k) {
			t.Errorf("expected CPU sensor %q", k)
		}
	}
	for _, k := range notCPU {
		if isCPUTempKey(k) {
			t.Errorf("did not expect CPU sensor %q", k)
		}
	}
}

func TestHWiNFOCPUScore(t *testing.T) {
	if hwinfoCPUScore("Total CPU Utility", "%") < 2 {
		t.Fatal("expected total cpu utility to score")
	}
	if hwinfoCPUScore("Total CPU Usage", "%") != 0 {
		t.Fatal("time-based usage must not win the headline")
	}
	if hwinfoCPUScore("Core 0 CPU Usage", "%") != 0 {
		t.Fatal("core usage should be ignored")
	}
	if hwinfoCPUScore("CPU Package Power", "W") != 0 {
		t.Fatal("power should be ignored")
	}
	if hwinfoCPUTimeScore("Total CPU Usage", "%") < 2 {
		t.Fatal("expected total cpu usage as the time-based figure")
	}
	if hwinfoCPUTimeScore("Total CPU Utility", "%") != 0 {
		t.Fatal("utility should not be recorded as time-based usage")
	}
}

func TestPreferCPUPackage(t *testing.T) {
	if !preferCPUKey("CPU Package", "Core 0") {
		t.Fatal("package should win over core")
	}
	if preferCPUKey("Core 0", "CPU Package") {
		t.Fatal("core should not replace package")
	}
	if !preferCPUKey("lhm:Core (Tctl/Tdie) /amdcpu/0/temperature/2", "lhm:CPU Package /amdcpu/0/temperature/0") {
		t.Fatal("AMD Tctl/Tdie should win over CPU Package")
	}
}

func TestGPUTempKey(t *testing.T) {
	gpu := []string{
		"lhm:GPU Core /gpu-nvidia/0/temperature/0",
		"lhm:GPU Memory Junction /gpu-nvidia/0/temperature/3",
		"hwinfo:GPU Temperature",
		"hwinfo:GPU Hot Spot",
		"lhm:GPU DTS /gpu-intel/0/temperature/0",
		"lhm:GPU Core /gpu-amd/0/temperature/0",
	}
	notGPU := []string{
		"lhm:Core (Tctl/Tdie) /amdcpu/0/temperature/2",
		"nvme_composite",
		`ACPI\ThermalZone\TZ10_0`,
		"lhm:Temperature #1 /lpc/it8696e/0/temperature/0",
		"lhm:Thermal Sensor Critical High Limit /memory/dimm/1/temperature/5",
	}
	for _, k := range gpu {
		if !isGPUTempKey(k) {
			t.Errorf("expected GPU sensor %q", k)
		}
	}
	for _, k := range notGPU {
		if isGPUTempKey(k) {
			t.Errorf("did not expect GPU sensor %q", k)
		}
	}
	if !preferGPUKey("lhm:GPU Core /gpu-nvidia/0/temperature/0", "lhm:GPU VR SoC /gpu-amd/0/temperature/4") {
		t.Fatal("nvidia gpu core should win over amd vr soc")
	}
	if preferGPUKey("lhm:GPU VR SoC /gpu-amd/0/temperature/4", "lhm:GPU Core /gpu-nvidia/0/temperature/0") {
		t.Fatal("amd vr soc should not replace nvidia gpu core")
	}
}

func TestPickTempsArbitrarySystems(t *testing.T) {
	type tc struct {
		name    string
		keys    []string
		wantCPU string
		wantGPU string
	}
	cases := []tc{
		{
			name: "amd cpu + nvidia dgpu + amd igpu",
			keys: []string{
				`ACPI\ThermalZone\TZ10_0`,
				"lhm:Temperature #1 /lpc/it8696e/0/temperature/0",
				"lhm:CPU Package /amdcpu/0/temperature/0",
				"lhm:Core (Tctl/Tdie) /amdcpu/0/temperature/2",
				"lhm:CCD1 (Tdie) /amdcpu/0/temperature/3",
				"lhm:Thermal Sensor Critical High Limit /memory/dimm/1/temperature/5",
				"lhm:GPU Core /gpu-nvidia/0/temperature/0",
				"lhm:GPU Memory Junction /gpu-nvidia/0/temperature/3",
				"lhm:GPU VR SoC /gpu-amd/0/temperature/4",
				"lhm:Composite Temperature /nvme/0/temperature/0",
				"lhm:Warning Temperature /nvme/0/temperature/10",
			},
			wantCPU: "Core (Tctl/Tdie)",
			wantGPU: "GPU Core /gpu-nvidia",
		},
		{
			name: "intel cpu + nvidia dgpu",
			keys: []string{
				"lhm:CPU Package /intelcpu/0/temperature/0",
				"lhm:Core #0 /intelcpu/0/temperature/1",
				"lhm:Core #1 /intelcpu/0/temperature/2",
				"lhm:GPU Core /gpu-nvidia/0/temperature/0",
				"lhm:GPU Hot Spot /gpu-nvidia/0/temperature/1",
				"lhm:GPU DTS /gpu-intel/0/temperature/0",
			},
			wantCPU: "CPU Package",
			wantGPU: "GPU Core /gpu-nvidia",
		},
		{
			name: "amd apu only",
			keys: []string{
				"lhm:Core (Tctl/Tdie) /amdcpu/0/temperature/2",
				"lhm:GPU Core /gpu-amd/0/temperature/0",
				"lhm:GPU VR SoC /gpu-amd/0/temperature/4",
			},
			wantCPU: "Core (Tctl/Tdie)",
			wantGPU: "GPU Core /gpu-amd",
		},
		{
			name: "intel igpu only",
			keys: []string{
				"lhm:CPU Package /intelcpu/0/temperature/0",
				"lhm:GPU DTS /gpu-intel/0/temperature/0",
			},
			wantCPU: "CPU Package",
			wantGPU: "GPU DTS",
		},
		{
			name: "hwinfo names",
			keys: []string{
				"hwinfo:CPU (Tctl/Tdie)",
				"hwinfo:CPU CCD1 (Tdie)",
				"hwinfo:GPU Temperature",
				"hwinfo:GPU Memory Junction Temperature",
			},
			wantCPU: "CPU (Tctl/Tdie)",
			wantGPU: "GPU Temperature",
		},
		{
			name: "linux hwmon",
			keys: []string{
				"coretemp_package_id_0",
				"coretemp_core_0",
				"nvme_composite",
				"amdgpu",
			},
			wantCPU: "coretemp_package_id_0",
			wantGPU: "amdgpu",
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			var readings []tempReading
			for i, k := range tc.keys {
				readings = append(readings, tempReading{Key: k, Celsius: 40 + float64(i)})
			}
			cpu, okCPU := pickCPUTemp(readings)
			gpu, okGPU := pickGPUTemp(readings)
			if !okCPU || !strings.Contains(cpu.Key, tc.wantCPU) {
				t.Fatalf("cpu got %q want substring %q", cpu.Key, tc.wantCPU)
			}
			if !okGPU || !strings.Contains(gpu.Key, tc.wantGPU) {
				t.Fatalf("gpu got %q want substring %q", gpu.Key, tc.wantGPU)
			}
		})
	}
}

func TestJunkTempKeys(t *testing.T) {
	for _, k := range []string{
		"lhm:Thermal Sensor Critical High Limit /memory/dimm/1/temperature/5",
		"lhm:Warning Temperature /nvme/0/temperature/10",
		"lhm:Temperature Sensor Resolution /memory/dimm/1/temperature/1",
	} {
		if !isJunkTempKey(k) {
			t.Errorf("expected junk %q", k)
		}
		if isCPUTempKey(k) || isGPUTempKey(k) {
			t.Errorf("junk should not classify as cpu/gpu %q", k)
		}
	}
}
