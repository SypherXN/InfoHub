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

type tempReading struct {
	Key     string
	Celsius float64
}

func Collect(now time.Time) (Snapshot, error) {
	var metrics []models.MetricPoint
	state := map[string]any{
		"goos":   runtime.GOOS,
		"goarch": runtime.GOARCH,
	}

	probe := startCPUUtility()
	percents, cpuErr := cpu.Percent(time.Second, false)
	utility, utilOK := probe.finish()
	hwCPU, hwOK := extraCPUUsage()
	hwTime, hwTimeOK := extraCPUTime()
	if cpuErr == nil && len(percents) > 0 {
		busy := percents[0]
		value := busy
		source := "processor_time"
		if utilOK {
			state["cpu_busy_percent"] = busy
			value = utility
			source = "processor_utility"
		}
		if hwTimeOK {
			state["cpu_hwinfo_usage_percent"] = hwTime
		}
		if hwOK {
			state["cpu_busy_percent"] = busy
			if utilOK {
				state["cpu_pdh_percent"] = utility
			}
			value = hwCPU
			source = "hwinfo"
		}
		state["cpu_source"] = source
		metrics = append(metrics, models.MetricPoint{
			Name: "cpu.usage_percent", Value: value, Unit: "percent", ObservedAt: now,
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

	var ramBytes, diskBytes uint64
	if vm, err := mem.VirtualMemory(); err == nil {
		ramBytes = vm.Total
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
		diskBytes = usage.Total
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
	metrics = append(metrics, collectGPUUsage(now, state)...)
	metrics = append(metrics, collectNetwork(now, state)...)
	metrics = append(metrics, collectServices(now, state)...)
	metrics = append(metrics, collectDiskHealth(now, state)...)
	metrics = append(metrics, collectCerts(now, state)...)
	collectHardware(state, ramBytes, diskBytes)

	if len(metrics) == 0 {
		return Snapshot{}, fmt.Errorf("no metrics collected")
	}
	return Snapshot{Metrics: metrics, State: state}, nil
}

func collectTemperatures(now time.Time, state map[string]any) []models.MetricPoint {
	var readings []tempReading
	// gopsutil returns a Warnings error when any hwmon file is unreadable
	// (iwlwifi often is). Successful sensors are still in the slice — do not
	// drop coretemp because one wireless chip returned ENODATA.
	temps, _ := sensors.SensorsTemperatures()
	for _, t := range temps {
		readings = append(readings, tempReading{Key: t.SensorKey, Celsius: t.Temperature})
	}
	readings = append(readings, extraHardware().temps...)

	var (
		out     []models.MetricPoint
		entries []map[string]any
		maxC    = math.NaN()
		cpuC    = math.NaN()
		gpuC    = math.NaN()
		cpuKey  string
		gpuKey  string
		maxKey  string
	)

	seen := map[string]struct{}{}
	for _, t := range readings {
		if _, dup := seen[t.Key]; dup {
			continue
		}
		if !validCelsius(t.Celsius) {
			continue
		}
		seen[t.Key] = struct{}{}
		entries = append(entries, map[string]any{
			"key":     t.Key,
			"celsius": t.Celsius,
		})

		if !isJunkTempKey(t.Key) && (math.IsNaN(maxC) || t.Celsius > maxC) {
			maxC = t.Celsius
			maxKey = t.Key
		}
		if preferCPUKey(t.Key, cpuKey) {
			cpuC = t.Celsius
			cpuKey = t.Key
		}
		if preferGPUKey(t.Key, gpuKey) {
			gpuC = t.Celsius
			gpuKey = t.Key
		}
	}

	if len(entries) == 0 {
		return nil
	}
	state["temperatures"] = capTemperatureEntries(entries, cpuKey, gpuKey, maxKey)
	if maxKey != "" {
		state["temp_max_sensor"] = maxKey
	}
	if cpuKey != "" {
		state["temp_cpu_sensor"] = cpuKey
	}
	if gpuKey != "" {
		state["temp_gpu_sensor"] = gpuKey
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
	if !math.IsNaN(gpuC) {
		out = append(out, models.MetricPoint{
			Name: "temp.gpu_celsius", Value: gpuC, Unit: "celsius", ObservedAt: now,
			Labels: map[string]string{"sensor": gpuKey},
		})
	}
	return out
}

const maxTemperatureEntries = 16

func capTemperatureEntries(entries []map[string]any, cpuKey, gpuKey, maxKey string) []map[string]any {
	if len(entries) <= maxTemperatureEntries {
		return entries
	}
	keep := map[string]struct{}{}
	for _, key := range []string{cpuKey, gpuKey, maxKey} {
		if key != "" {
			keep[key] = struct{}{}
		}
	}
	out := make([]map[string]any, 0, maxTemperatureEntries)
	for _, e := range entries {
		key, _ := e["key"].(string)
		if _, ok := keep[key]; ok {
			out = append(out, e)
		}
	}
	for _, e := range entries {
		if len(out) >= maxTemperatureEntries {
			break
		}
		key, _ := e["key"].(string)
		if _, ok := keep[key]; ok {
			continue
		}
		out = append(out, e)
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

func hwinfoCPUScore(label, unit string) int {
	u := strings.ToLower(unit)
	if !strings.Contains(u, "%") {
		return 0
	}
	l := strings.ToLower(strings.TrimSpace(label))
	if strings.Contains(l, "core") || strings.Contains(l, "thread") || strings.Contains(l, "ccd") || strings.Contains(l, "power") || strings.Contains(l, "clock") || strings.Contains(l, "limit") {
		return 0
	}
	// Task Manager's overall CPU number is Processor Utility (frequency-scaled),
	// not classic % Processor Time. HWiNFO exposes both; only Utility should
	// win the headline. "Total CPU Usage" is the lower time-based figure.
	switch {
	case l == "total cpu utility" || l == "cpu total utility" || l == "total cpu utilization":
		return 3
	case strings.Contains(l, "total") && strings.Contains(l, "cpu") && strings.Contains(l, "util"):
		return 2
	default:
		return 0
	}
}

func hwinfoCPUTimeScore(label, unit string) int {
	u := strings.ToLower(unit)
	if !strings.Contains(u, "%") {
		return 0
	}
	l := strings.ToLower(strings.TrimSpace(label))
	if strings.Contains(l, "core") || strings.Contains(l, "thread") || strings.Contains(l, "ccd") || strings.Contains(l, "util") || strings.Contains(l, "limit") {
		return 0
	}
	switch {
	case l == "total cpu usage" || l == "cpu total usage":
		return 2
	case strings.Contains(l, "total") && strings.Contains(l, "cpu") && strings.Contains(l, "usage"):
		return 1
	default:
		return 0
	}
}

func rootMount() string {
	if runtime.GOOS == "windows" {
		return `C:\`
	}
	return "/"
}
