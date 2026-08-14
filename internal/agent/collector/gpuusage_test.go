package collector

import "testing"

func TestGPUUsageScore(t *testing.T) {
	want := []string{
		"lhm:GPU Core /gpu-nvidia/0/load/0",
		"hwinfo:GPU Core Load",
		"nvidia-smi",
		"amdgpu:/sys/class/drm/card0/device/gpu_busy_percent",
		"lhm:GPU Core /gpu-amd/0/load/0",
	}
	for _, k := range want {
		if gpuUsageScore(k) == 0 {
			t.Errorf("expected GPU usage sensor %q", k)
		}
	}
	skip := []string{
		"lhm:GPU Memory /gpu-nvidia/0/load/3",
		"lhm:GPU Memory Controller /gpu-nvidia/0/load/1",
		"lhm:GPU Video Engine /gpu-nvidia/0/load/2",
		"hwinfo:GPU Memory Usage",
		"lhm:CPU Total /intelcpu/0/load/0",
		"hwinfo:Total CPU Utility",
	}
	for _, k := range skip {
		if gpuUsageScore(k) != 0 {
			t.Errorf("did not expect GPU usage sensor %q", k)
		}
	}
	if gpuUsageScore("lhm:GPU Core /gpu-nvidia/0/load/0") <= gpuUsageScore("lhm:GPU Core /gpu-amd/0/load/0") {
		t.Fatal("nvidia dGPU load should beat amd iGPU load")
	}
	if gpuUsageScore("nvidia-smi") <= gpuUsageScore("lhm:GPU Core /gpu-amd/0/load/0") {
		t.Fatal("nvidia-smi should beat amd iGPU load")
	}
}

func TestPickGPUUsage(t *testing.T) {
	got, ok := pickGPUUsage([]usageReading{
		{Key: "lhm:GPU Core /gpu-amd/0/load/0", Percent: 8},
		{Key: "lhm:GPU Memory /gpu-nvidia/0/load/3", Percent: 40},
		{Key: "lhm:GPU Core /gpu-nvidia/0/load/0", Percent: 22},
		{Key: "nvidia-smi", Percent: 21},
	})
	if !ok {
		t.Fatal("expected a GPU usage pick")
	}
	if got.Key != "lhm:GPU Core /gpu-nvidia/0/load/0" || got.Percent != 22 {
		t.Fatalf("got %+v", got)
	}
}

func TestParseNvidiaSMIUsage(t *testing.T) {
	v, ok := parseNvidiaSMIUsage("12\n")
	if !ok || v != 12 {
		t.Fatalf("single gpu: %v %v", v, ok)
	}
	v, ok = parseNvidiaSMIUsage("4\n88\n")
	if !ok || v != 88 {
		t.Fatalf("max of two gpus: %v %v", v, ok)
	}
	if _, ok := parseNvidiaSMIUsage("[N/A]\n"); ok {
		t.Fatal("N/A should be ignored")
	}
}
