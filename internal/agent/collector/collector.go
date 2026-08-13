package collector

import (
	"fmt"
	"math"
	"runtime"
	"strings"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/shirou/gopsutil/v4/cpu"
	"github.com/shirou/gopsutil/v4/disk"
	"github.com/shirou/gopsutil/v4/host"
	"github.com/shirou/gopsutil/v4/load"
	"github.com/shirou/gopsutil/v4/mem"
	"github.com/shirou/gopsutil/v4/net"
	"github.com/shirou/gopsutil/v4/sensors"
)

type Snapshot struct {
	Metrics []models.MetricPoint
	State   map[string]any
}

func Collect(now time.Time) (Snapshot, error) {
	var metrics []models.MetricPoint
	state := map[string]any{
		"goos":   runtime.GOOS,
		"goarch": runtime.GOARCH,
	}

	if percents, err := cpu.Percent(0, false); err == nil && len(percents) > 0 {
		metrics = append(metrics, models.MetricPoint{
			Name: "cpu.usage_percent", Value: percents[0], Unit: "percent", ObservedAt: now,
		})
	}
	if counts, err := cpu.Counts(true); err == nil {
		metrics = append(metrics, models.MetricPoint{
			Name: "cpu.count", Value: float64(counts), Unit: "cores", ObservedAt: now,
		})
		state["cpu_count"] = counts
	}
	if avg, err := load.Avg(); err == nil {
		metrics = append(metrics,
			models.MetricPoint{Name: "cpu.load1", Value: avg.Load1, Unit: "load", ObservedAt: now},
			models.MetricPoint{Name: "cpu.load5", Value: avg.Load5, Unit: "load", ObservedAt: now},
			models.MetricPoint{Name: "cpu.load15", Value: avg.Load15, Unit: "load", ObservedAt: now},
		)
	}

	if vm, err := mem.VirtualMemory(); err == nil {
		metrics = append(metrics,
			models.MetricPoint{Name: "mem.used_percent", Value: vm.UsedPercent, Unit: "percent", ObservedAt: now},
			models.MetricPoint{Name: "mem.total_bytes", Value: float64(vm.Total), Unit: "bytes", ObservedAt: now},
			models.MetricPoint{Name: "mem.used_bytes", Value: float64(vm.Used), Unit: "bytes", ObservedAt: now},
			models.MetricPoint{Name: "mem.available_bytes", Value: float64(vm.Available), Unit: "bytes", ObservedAt: now},
		)
	}
	if sm, err := mem.SwapMemory(); err == nil {
		metrics = append(metrics,
			models.MetricPoint{Name: "swap.used_percent", Value: sm.UsedPercent, Unit: "percent", ObservedAt: now},
			models.MetricPoint{Name: "swap.total_bytes", Value: float64(sm.Total), Unit: "bytes", ObservedAt: now},
			models.MetricPoint{Name: "swap.used_bytes", Value: float64(sm.Used), Unit: "bytes", ObservedAt: now},
		)
	}

	// Prefer root filesystem as the primary disk metric; keep full list in state.
	if usage, err := disk.Usage(rootMount()); err == nil {
		metrics = append(metrics,
			models.MetricPoint{Name: "disk.used_percent", Value: usage.UsedPercent, Unit: "percent", ObservedAt: now},
			models.MetricPoint{Name: "disk.total_bytes", Value: float64(usage.Total), Unit: "bytes", ObservedAt: now},
			models.MetricPoint{Name: "disk.used_bytes", Value: float64(usage.Used), Unit: "bytes", ObservedAt: now},
		)
	}
	parts, err := disk.Partitions(false)
	if err == nil {
		var disks []map[string]any
		for _, p := range parts {
			usage, err := disk.Usage(p.Mountpoint)
			if err != nil {
				continue
			}
			if usage.Total < 1<<30 {
				continue
			}
			disks = append(disks, map[string]any{
				"mount": p.Mountpoint, "fstype": p.Fstype,
				"total_bytes": usage.Total, "used_bytes": usage.Used, "used_percent": usage.UsedPercent,
			})
		}
		state["disks"] = disks
	}

	if iocounters, err := net.IOCounters(false); err == nil && len(iocounters) > 0 {
		c := iocounters[0]
		metrics = append(metrics,
			models.MetricPoint{Name: "net.bytes_sent", Value: float64(c.BytesSent), Unit: "bytes", ObservedAt: now},
			models.MetricPoint{Name: "net.bytes_recv", Value: float64(c.BytesRecv), Unit: "bytes", ObservedAt: now},
		)
	}

	if hi, err := host.Info(); err == nil {
		metrics = append(metrics, models.MetricPoint{
			Name: "host.uptime_seconds", Value: float64(hi.Uptime), Unit: "seconds", ObservedAt: now,
		})
		state["hostname"] = hi.Hostname
		state["platform"] = hi.Platform
		state["platform_version"] = hi.PlatformVersion
		state["uptime_seconds"] = hi.Uptime
		state["boot_time"] = hi.BootTime
	}

	metrics = append(metrics, collectTemperatures(now, state)...)
	metrics = append(metrics, collectNetwork(now, state)...)

	if len(metrics) == 0 {
		return Snapshot{}, fmt.Errorf("no metrics collected")
	}
	return Snapshot{Metrics: metrics, State: state}, nil
}

func collectTemperatures(now time.Time, state map[string]any) []models.MetricPoint {
	temps, err := sensors.SensorsTemperatures()
	if err != nil || len(temps) == 0 {
		return nil
	}

	var (
		out     []models.MetricPoint
		entries []map[string]any
		maxC    = math.NaN()
		cpuC    = math.NaN()
		cpuKey  string
		maxKey  string
	)

	for _, t := range temps {
		if !validCelsius(t.Temperature) {
			continue
		}
		entries = append(entries, map[string]any{
			"key":      t.SensorKey,
			"celsius":  t.Temperature,
			"high":     t.High,
			"critical": t.Critical,
		})

		if math.IsNaN(maxC) || t.Temperature > maxC {
			maxC = t.Temperature
			maxKey = t.SensorKey
		}
		if isCPUTempKey(t.SensorKey) {
			// Prefer package/SOC sensors over individual cores when multiple match.
			if math.IsNaN(cpuC) || preferCPUKey(t.SensorKey, cpuKey) {
				cpuC = t.Temperature
				cpuKey = t.SensorKey
			}
		}
	}

	if len(entries) == 0 {
		return nil
	}
	state["temperatures"] = entries
	if maxKey != "" {
		state["temp_max_sensor"] = maxKey
	}
	if cpuKey != "" {
		state["temp_cpu_sensor"] = cpuKey
	}

	if !math.IsNaN(maxC) {
		out = append(out, models.MetricPoint{
			Name: "temp.max_celsius", Value: maxC, Unit: "celsius", ObservedAt: now,
			Labels: map[string]string{"sensor": maxKey},
		})
	}
	if !math.IsNaN(cpuC) {
		out = append(out, models.MetricPoint{
			Name: "temp.cpu_celsius", Value: cpuC, Unit: "celsius", ObservedAt: now,
			Labels: map[string]string{"sensor": cpuKey},
		})
	}
	return out
}

func validCelsius(v float64) bool {
	if math.IsNaN(v) || math.IsInf(v, 0) {
		return false
	}
	// Reject obviously bogus hwmon readings.
	return v > -40 && v < 150
}

func isCPUTempKey(key string) bool {
	k := strings.ToLower(key)
	for _, needle := range []string{
		"coretemp", "k10temp", "cpu", "package", "soc", "zenpower", "cpu_thermal", "x86_pkg",
	} {
		if strings.Contains(k, needle) {
			return true
		}
	}
	return false
}

func preferCPUKey(candidate, current string) bool {
	if current == "" {
		return true
	}
	c := strings.ToLower(candidate)
	cur := strings.ToLower(current)
	score := func(s string) int {
		switch {
		case strings.Contains(s, "package"), strings.Contains(s, "soc"), strings.Contains(s, "pkg"):
			return 3
		case strings.Contains(s, "coretemp"), strings.Contains(s, "k10temp"):
			return 2
		case strings.Contains(s, "cpu"):
			return 1
		default:
			return 0
		}
	}
	return score(c) > score(cur)
}

func rootMount() string {
	if runtime.GOOS == "windows" {
		return `C:\`
	}
	return "/"
}
