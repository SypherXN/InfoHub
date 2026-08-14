package collector

import (
	"context"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

type usageReading struct {
	Key     string
	Percent float64
}

type extraHardwareSnapshot struct {
	temps []tempReading
	loads []usageReading
}

func gpuUsageScore(key string) int {
	if key == "" {
		return 0
	}
	k := normTempKey(key)
	if looksLikeCPUHardware(k) {
		return 0
	}
	if containsAny(k,
		"memory", "mem controller", "video", "encode", "decode", "nvenc", "nvdec",
		"copy", "overlay", "fan", "power", "clock", "hot spot", "hotspot",
		"vram", "frame buffer", "pcie", "media engine", "compute engine",
		"shader", "limit",
	) {
		return 0
	}

	hw := 0
	switch {
	case containsAny(k, "/gpu-nvidia/", "nvidiagpu", "geforce", "rtx ", "gtx ", "nvidia-smi"):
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
	case containsAny(k, "gpu core", "core load", "/load/0", "gpu_busy"):
		name = 50
	case containsAny(k, "gpu usage", "gpu load", "gpu util", "nvidia-smi"):
		name = 45
	case containsAny(k, "d3d", "3d"):
		name = 20
	}
	return hw + name
}

func pickGPUUsage(readings []usageReading) (usageReading, bool) {
	bestScore := 0
	var best usageReading
	for _, r := range readings {
		if r.Percent < 0 || r.Percent > 100 || math.IsNaN(r.Percent) {
			continue
		}
		s := gpuUsageScore(r.Key)
		if s > bestScore {
			bestScore = s
			best = r
		}
	}
	return best, bestScore > 0
}

func collectGPUUsage(now time.Time, state map[string]any) []models.MetricPoint {
	var readings []usageReading
	readings = append(readings, extraHardware().loads...)
	if v, ok := nvidiaSMIUsage(); ok {
		readings = append(readings, usageReading{Key: "nvidia-smi", Percent: v})
	}
	readings = append(readings, amdSysfsBusy()...)
	got, ok := pickGPUUsage(readings)
	if !ok {
		return nil
	}
	state["gpu_usage_sensor"] = got.Key
	return []models.MetricPoint{{
		Name: "gpu.usage_percent", Value: got.Percent, Unit: "percent", ObservedAt: now,
		Labels: map[string]string{"sensor": got.Key},
	}}
}

var nvidiaSMICache struct {
	mu  sync.Mutex
	at  time.Time
	val float64
	ok  bool
}

func nvidiaSMIUsage() (float64, bool) {
	nvidiaSMICache.mu.Lock()
	defer nvidiaSMICache.mu.Unlock()
	if time.Since(nvidiaSMICache.at) < 1500*time.Millisecond {
		return nvidiaSMICache.val, nvidiaSMICache.ok
	}
	val, ok := nvidiaSMIUsageUncached()
	nvidiaSMICache.val = val
	nvidiaSMICache.ok = ok
	nvidiaSMICache.at = time.Now()
	return val, ok
}

func nvidiaSMIUsageUncached() (float64, bool) {
	if _, err := exec.LookPath("nvidia-smi"); err != nil {
		return 0, false
	}
	ctx, cancel := context.WithTimeout(context.Background(), 400*time.Millisecond)
	defer cancel()
	out, err := exec.CommandContext(ctx, "nvidia-smi",
		"--query-gpu=utilization.gpu", "--format=csv,noheader,nounits").Output()
	if err != nil {
		return 0, false
	}
	return parseNvidiaSMIUsage(string(out))
}

func parseNvidiaSMIUsage(raw string) (float64, bool) {
	best := math.NaN()
	for _, line := range strings.Split(raw, "\n") {
		line = strings.TrimSpace(strings.TrimSuffix(strings.TrimSpace(line), "%"))
		if line == "" || strings.EqualFold(line, "[n/a]") || strings.EqualFold(line, "n/a") {
			continue
		}
		v, err := strconv.ParseFloat(line, 64)
		if err != nil || v < 0 || v > 100 {
			continue
		}
		if math.IsNaN(best) || v > best {
			best = v
		}
	}
	return best, !math.IsNaN(best)
}

func amdSysfsBusy() []usageReading {
	matches, err := filepath.Glob("/sys/class/drm/card*/device/gpu_busy_percent")
	if err != nil {
		return nil
	}
	var out []usageReading
	for _, path := range matches {
		raw, err := os.ReadFile(path)
		if err != nil {
			continue
		}
		v, err := strconv.ParseFloat(strings.TrimSpace(string(raw)), 64)
		if err != nil || v < 0 || v > 100 {
			continue
		}
		out = append(out, usageReading{Key: "amdgpu:" + path, Percent: v})
	}
	return out
}
