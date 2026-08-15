package collector

import (
	"context"
	"os/exec"
	"runtime"
	"strings"
	"time"

	"github.com/shirou/gopsutil/v4/cpu"
	"github.com/shirou/gopsutil/v4/host"
)

func collectHardware(state map[string]any, ramBytes, diskBytes uint64) {
	hw := map[string]any{
		"arch": runtime.GOARCH,
	}
	if infos, err := cpu.Info(); err == nil {
		for _, info := range infos {
			if model := cleanCPUModel(info.ModelName); model != "" {
				hw["cpu_model"] = model
				break
			}
		}
	}
	if n, err := cpu.Counts(true); err == nil && n > 0 {
		hw["cpu_cores"] = n
	}
	if n, err := cpu.Counts(false); err == nil && n > 0 {
		hw["cpu_physical"] = n
	}
	if ramBytes > 0 {
		hw["ram_bytes"] = ramBytes
	}
	if diskBytes > 0 {
		hw["disk_bytes"] = diskBytes
	}
	if hi, err := host.Info(); err == nil {
		if v := strings.TrimSpace(hi.VirtualizationSystem); v != "" && !ignoreHardwareValue(v) {
			hw["virtualization"] = v
		}
		if v := strings.TrimSpace(hi.KernelVersion); v != "" {
			hw["kernel"] = v
		}
	}
	if vendor, product := dmiIdentity(); vendor != "" || product != "" {
		if vendor != "" {
			hw["vendor"] = vendor
		}
		if product != "" {
			hw["machine"] = product
		}
	}
	if gpu := gpuProductName(); gpu != "" {
		hw["gpu"] = gpu
	}
	state["hardware"] = hw
}

func cleanCPUModel(raw string) string {
	s := strings.TrimSpace(raw)
	if s == "" {
		return ""
	}
	repl := []string{"(R)", "(r)", "(TM)", "(tm)", "®", "™"}
	for _, token := range repl {
		s = strings.ReplaceAll(s, token, "")
	}
	return strings.Join(strings.Fields(s), " ")
}

func ignoreHardwareValue(raw string) bool {
	s := strings.TrimSpace(strings.ToLower(raw))
	switch s {
	case "", "none", "default string", "to be filled by o.e.m.", "to be filled by o.e.m",
		"not specified", "not available", "system product name", "system manufacturer",
		"invalid", "unknown":
		return true
	}
	return false
}

func gpuProductName() string {
	if _, err := exec.LookPath("nvidia-smi"); err != nil {
		return ""
	}
	ctx, cancel := context.WithTimeout(context.Background(), 400*time.Millisecond)
	defer cancel()
	out, err := exec.CommandContext(ctx, "nvidia-smi", "--query-gpu=name", "--format=csv,noheader").Output()
	if err != nil {
		return ""
	}
	var names []string
	seen := map[string]struct{}{}
	for _, line := range strings.Split(string(out), "\n") {
		name := strings.TrimSpace(line)
		if name == "" || strings.EqualFold(name, "[n/a]") || strings.EqualFold(name, "n/a") {
			continue
		}
		if _, dup := seen[name]; dup {
			continue
		}
		seen[name] = struct{}{}
		names = append(names, name)
	}
	return strings.Join(names, ", ")
}
