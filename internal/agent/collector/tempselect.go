package collector

import "strings"

func normTempKey(key string) string {
	return strings.ToLower(strings.ReplaceAll(key, `\`, `/`))
}

func containsAny(k string, needles ...string) bool {
	for _, n := range needles {
		if strings.Contains(k, n) {
			return true
		}
	}
	return false
}

// isJunkTempKey is true for thresholds, limits, and other non-readings that
// LibreHardwareMonitor still exposes as Temperature sensors.
func isJunkTempKey(key string) bool {
	k := normTempKey(key)
	return containsAny(k,
		"limit",
		"resolution",
		"distance to",
		"tjmax",
		"t.junction max",
		"warning temperature",
		"critical temperature",
		"max operating",
		"throttle temperature",
	)
}

func looksLikeCPUHardware(k string) bool {
	return containsAny(k,
		"/intelcpu/", "/amdcpu/", "/cpu/",
		"intelcpu", "amdcpu",
		"coretemp", "k10temp", "zenpower",
		"cpu_thermal", "x86_pkg",
	)
}

func looksLikeGPUHardware(k string) bool {
	return containsAny(k,
		"/gpu-nvidia/", "/gpu-amd/", "/gpu-intel/", "/atigpu/",
		"nvidiagpu", "amdgpu", "intelgpu", "atigpu",
		"geforce", "radeon", "intel arc",
	) || (strings.Contains(k, "gpu") && !looksLikeCPUHardware(k))
}

func cpuTempScore(key string) int {
	if key == "" || isJunkTempKey(key) {
		return 0
	}
	k := normTempKey(key)
	if looksLikeGPUHardware(k) && !looksLikeCPUHardware(k) {
		return 0
	}
	if containsAny(k, "thermalzone", "acpi/", "nvme", "/lpc/", "/memory/", "dimm", "/hdd/", "/nic/", "wifi") {
		return 0
	}

	score := 0
	if looksLikeCPUHardware(k) {
		score += 100
	}

	switch {
	// AMD die (Tctl/Tdie) beats a sibling "CPU Package" reading on the same chip.
	case containsAny(k, "tctl/tdie", "cpu die", "cpu_die") ||
		(strings.Contains(k, "tctl") && !strings.Contains(k, "ccd")) ||
		(strings.Contains(k, "tdie") && !strings.Contains(k, "ccd")):
		score += 52
	case containsAny(k, "cpu package", "package id", "x86_pkg", "cpu-package", "cpupackage"):
		score += 50
	case containsAny(k, "cpu max", "cpu average"):
		score += 40
	case strings.Contains(k, "package") && (looksLikeCPUHardware(k) || strings.Contains(k, "cpu") || strings.Contains(k, "coretemp")):
		score += 45
	case strings.Contains(k, "ccd") && strings.Contains(k, "average"):
		score += 30
	case strings.Contains(k, "ccd") && strings.Contains(k, "max"):
		score += 28
	case strings.Contains(k, "ccd"):
		score += 18
	case containsAny(k, "k10temp", "zenpower", "coretemp"):
		score += 40
	case strings.Contains(k, "cpu") && containsAny(k, "temp", "core", "thermal"):
		score += 20
	}

	if score == 0 && looksLikeCPUHardware(k) {
		score = 15
	}
	return score
}

func gpuTempScore(key string) int {
	if key == "" || isJunkTempKey(key) {
		return 0
	}
	k := normTempKey(key)
	if looksLikeCPUHardware(k) {
		return 0
	}
	if containsAny(k, "thermalzone", "nvme", "/lpc/", "/memory/", "dimm", "/hdd/", "/nic/") {
		return 0
	}

	hw := 0
	switch {
	case containsAny(k, "/gpu-nvidia/", "nvidiagpu", "geforce", "rtx ", "gtx "):
		hw = 100
	case containsAny(k, "/gpu-amd/", "/atigpu/", "amdgpu", "radeon"):
		hw = 70
	case containsAny(k, "/gpu-intel/", "intelgpu", "intel arc", "iris xe", "iris plus"):
		hw = 40
	case strings.Contains(k, "gpu"):
		hw = 25
	}
	if hw == 0 {
		return 0
	}

	name := 10
	switch {
	case containsAny(k, "gpu core", "gpu temperature", "gpu dts", "gpu die"):
		name = 50
	case containsAny(k, "hot spot", "hotspot"):
		name = 35
	case containsAny(k, "memory junction", "mem junct"):
		name = 8
	case containsAny(k, "vr soc", "vr mem", "gpu vr", "vrm"):
		name = 2
	case strings.Contains(k, "gpu") && strings.Contains(k, "temp"):
		name = 30
	}
	return hw + name
}

func isCPUTempKey(key string) bool { return cpuTempScore(key) > 0 }
func isGPUTempKey(key string) bool { return gpuTempScore(key) > 0 }

func preferCPUKey(candidate, current string) bool {
	if current == "" {
		return cpuTempScore(candidate) > 0
	}
	return cpuTempScore(candidate) > cpuTempScore(current)
}

func preferGPUKey(candidate, current string) bool {
	if current == "" {
		return gpuTempScore(candidate) > 0
	}
	return gpuTempScore(candidate) > gpuTempScore(current)
}

func pickCPUTemp(readings []tempReading) (tempReading, bool) {
	return pickBestTemp(readings, cpuTempScore)
}

func pickGPUTemp(readings []tempReading) (tempReading, bool) {
	return pickBestTemp(readings, gpuTempScore)
}

func pickBestTemp(readings []tempReading, scoreFn func(string) int) (tempReading, bool) {
	bestScore := 0
	var best tempReading
	for _, t := range readings {
		if !validCelsius(t.Celsius) {
			continue
		}
		s := scoreFn(t.Key)
		if s > bestScore {
			bestScore = s
			best = t
		}
	}
	return best, bestScore > 0
}
