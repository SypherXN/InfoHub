package store

import (
	"encoding/json"

	"github.com/SypherXN/InfoHub/internal/models"
)

func metricsFromModule(payload models.ModuleDataPayload) []models.MetricPoint {
	switch payload.ModuleID {
	case "speedtest":
		return metricsFromSpeedtest(payload)
	case "cyberpower":
		return metricsFromCyberpower(payload)
	case "kestrel":
		return metricsFromKestrel(payload)
	default:
		return nil
	}
}

func metricsFromSpeedtest(payload models.ModuleDataPayload) []models.MetricPoint {
	if payload.Data == nil {
		return nil
	}
	result, _ := payload.Data["result"].(map[string]any)
	if result == nil {
		return nil
	}
	obs := payload.ObservedAt
	labels := map[string]string{}
	if p, ok := result["provider"].(string); ok && p != "" {
		labels["provider"] = p
	}
	var out []models.MetricPoint
	if v, ok := asFloat(result["download_mbps"]); ok {
		out = append(out, models.MetricPoint{
			Name: "speedtest.download_mbps", Value: v, Unit: "mbps", Labels: labels, ObservedAt: obs,
		})
	}
	if v, ok := asFloat(result["upload_mbps"]); ok {
		out = append(out, models.MetricPoint{
			Name: "speedtest.upload_mbps", Value: v, Unit: "mbps", Labels: labels, ObservedAt: obs,
		})
	}
	if v, ok := asFloat(result["ping_ms"]); ok {
		out = append(out, models.MetricPoint{
			Name: "speedtest.ping_ms", Value: v, Unit: "ms", Labels: labels, ObservedAt: obs,
		})
	}
	return out
}

func metricsFromCyberpower(payload models.ModuleDataPayload) []models.MetricPoint {
	battery := nestedMap(payload.Data, "battery")
	output := nestedMap(payload.Data, "output")
	obs := payload.ObservedAt
	var out []models.MetricPoint
	if v, ok := asFloat(battery["capacity_percent"]); ok {
		out = append(out, models.MetricPoint{
			Name: "cyberpower.battery_percent", Value: v, Unit: "percent", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(output["load_percent"]); ok {
		out = append(out, models.MetricPoint{
			Name: "cyberpower.load_percent", Value: v, Unit: "percent", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(output["watts"]); ok {
		out = append(out, models.MetricPoint{
			Name: "cyberpower.watts", Value: v, Unit: "W", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(output["voltage"]); ok {
		out = append(out, models.MetricPoint{
			Name: "cyberpower.output_voltage", Value: v, Unit: "V", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(battery["runtime_minutes"]); ok {
		out = append(out, models.MetricPoint{
			Name: "cyberpower.runtime_minutes", Value: v, Unit: "min", ObservedAt: obs,
		})
	}
	return out
}

func metricsFromKestrel(payload models.ModuleDataPayload) []models.MetricPoint {
	if payload.Data == nil {
		return nil
	}
	obs := payload.ObservedAt
	var out []models.MetricPoint
	if v, ok := asFloat(payload.Data["decode_tps"]); ok {
		out = append(out, models.MetricPoint{
			Name: "kestrel.decode_tps", Value: v, Unit: "tok/s", ObservedAt: obs,
		})
	}
	gpu := nestedMap(payload.Data, "gpu")
	if v, ok := asFloat(gpu["util_percent"]); ok {
		out = append(out, models.MetricPoint{
			Name: "kestrel.gpu_util_percent", Value: v, Unit: "percent", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(gpu["mem_used_mib"]); ok {
		out = append(out, models.MetricPoint{
			Name: "kestrel.vram_mib", Value: v, Unit: "MiB", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(gpu["temp_c"]); ok {
		out = append(out, models.MetricPoint{
			Name: "kestrel.gpu_temp_c", Value: v, Unit: "celsius", ObservedAt: obs,
		})
	}
	if v, ok := asFloat(gpu["power_w"]); ok {
		out = append(out, models.MetricPoint{
			Name: "kestrel.power_w", Value: v, Unit: "W", ObservedAt: obs,
		})
	}
	return out
}

func nestedMap(m map[string]any, key string) map[string]any {
	if m == nil {
		return map[string]any{}
	}
	v, _ := m[key].(map[string]any)
	if v == nil {
		return map[string]any{}
	}
	return v
}

func asFloat(v any) (float64, bool) {
	switch t := v.(type) {
	case float64:
		return t, true
	case float32:
		return float64(t), true
	case int:
		return float64(t), true
	case int64:
		return float64(t), true
	case json.Number:
		f, err := t.Float64()
		return f, err == nil
	default:
		return 0, false
	}
}
