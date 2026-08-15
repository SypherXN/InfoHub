package store

import (
	"math"

	"github.com/SypherXN/InfoHub/internal/models"
)

const (
	maxDashboardTemps       = 16
	maxDashboardCurvePoints = 24
)

// DownsampleHistory keeps first/last samples and evenly spaced points in between.
func DownsampleHistory(samples []models.HistorySample, maxPoints int) []models.HistorySample {
	n := len(samples)
	if maxPoints <= 0 || n <= maxPoints {
		return samples
	}
	idx := downsampleIndexes(n, maxPoints)
	out := make([]models.HistorySample, len(idx))
	for i, j := range idx {
		out[i] = samples[j]
	}
	return out
}

func downsampleIndexes(n, max int) []int {
	if n <= 0 {
		return nil
	}
	if max <= 1 {
		return []int{n - 1}
	}
	last := n - 1
	step := float64(last) / float64(max-1)
	out := make([]int, 0, max)
	prev := -1
	for i := 0; i < max; i++ {
		idx := int(math.Round(float64(i) * step))
		if idx <= prev {
			idx = prev + 1
		}
		if idx > last {
			idx = last
		}
		if idx == prev {
			continue
		}
		out = append(out, idx)
		prev = idx
	}
	return out
}

func downsampleAny(items []any, max int) []any {
	n := len(items)
	if max <= 0 || n <= max {
		return items
	}
	idx := downsampleIndexes(n, max)
	out := make([]any, len(idx))
	for i, j := range idx {
		out[i] = items[j]
	}
	return out
}

func slimHostState(state map[string]any) {
	if state == nil {
		return
	}
	if temps, ok := state["temperatures"].([]any); ok && len(temps) > maxDashboardTemps {
		state["temperatures"] = temps[:maxDashboardTemps]
	}
}

func slimModulePayload(moduleID string, data map[string]any) {
	if data == nil || moduleID != "mtalab" {
		return
	}
	lanes, ok := data["lanes"].([]any)
	if !ok {
		return
	}
	for _, raw := range lanes {
		lane, ok := raw.(map[string]any)
		if !ok {
			continue
		}
		curve, ok := lane["curve"].([]any)
		if !ok || len(curve) <= maxDashboardCurvePoints {
			continue
		}
		lane["curve"] = downsampleAny(curve, maxDashboardCurvePoints)
	}
}
