//go:build !windows

package collector

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

var wholeDiskName = regexp.MustCompile(`^(nvme\d+n\d+|sd[a-z]+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|mmcblk\d+)$`)

func diskHealthSource() string { return "smartctl" }

func readDiskHealth() []diskHealthRow {
	devs := listSysBlockDisks()
	if len(devs) == 0 {
		return nil
	}
	out := make([]diskHealthRow, len(devs))
	bin := smartctlPath()
	var wg sync.WaitGroup
	sem := make(chan struct{}, 3)
	for i, dev := range devs {
		out[i] = *sysfsDiskRow(dev)
		if bin == "" {
			continue
		}
		wg.Add(1)
		go func(i int, dev string) {
			defer wg.Done()
			sem <- struct{}{}
			defer func() { <-sem }()
			if parsed, ok := runSmartctl(dev); ok {
				row := out[i]
				mergeSmart(&row, parsed)
				out[i] = row
			}
		}(i, dev)
	}
	wg.Wait()
	return out
}

func listSysBlockDisks() []string {
	entries, err := os.ReadDir("/sys/block")
	if err != nil {
		return nil
	}
	var out []string
	for _, e := range entries {
		name := e.Name()
		if !wholeDiskName.MatchString(name) {
			continue
		}
		if virtualSysBlock(name) {
			continue
		}
		out = append(out, name)
		if len(out) >= 8 {
			break
		}
	}
	return out
}

func virtualSysBlock(name string) bool {
	p := filepath.Join("/sys/block", name, "device")
	target, err := filepath.EvalSymlinks(p)
	if err != nil {
		return false
	}
	low := strings.ToLower(target)
	return strings.Contains(low, "/virtual/")
}

func sysfsDiskRow(name string) *diskHealthRow {
	row := &diskHealthRow{
		Name:   name,
		Model:  strings.TrimSpace(readSysFile(filepath.Join("/sys/block", name, "device", "model"))),
		Media:  sysfsMedia(name),
		Health: "unknown",
		Smart:  "unavailable",
	}
	if row.Model == "" {
		row.Model = strings.TrimSpace(readSysFile(filepath.Join("/sys/class/nvme", nvmeCtl(name), "model")))
	}
	if row.Model == "" {
		row.Model = name
	}
	return row
}

func nvmeCtl(name string) string {
	if strings.HasPrefix(name, "nvme") {
		if i := strings.LastIndex(name, "n"); i > 4 {
			return name[:i]
		}
	}
	return ""
}

func sysfsMedia(name string) string {
	if strings.HasPrefix(name, "nvme") {
		return "nvme"
	}
	rot := strings.TrimSpace(readSysFile(filepath.Join("/sys/block", name, "queue", "rotational")))
	if rot == "0" {
		return "ssd"
	}
	if rot == "1" {
		return "hdd"
	}
	return "unknown"
}

func readSysFile(path string) string {
	b, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(b))
}

func smartctlPath() string {
	for _, p := range []string{"/usr/sbin/smartctl", "/usr/bin/smartctl"} {
		if _, err := os.Stat(p); err == nil {
			return p
		}
	}
	p, err := exec.LookPath("smartctl")
	if err != nil {
		return ""
	}
	return p
}

func runSmartctl(name string) (diskHealthRow, bool) {
	bin := smartctlPath()
	if bin == "" {
		return diskHealthRow{}, false
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, bin, "-n", "standby", "-j", "-H", "-A", "/dev/"+name)
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C"}
	out, err := cmd.Output()
	if len(out) == 0 {
		if err != nil && ctx.Err() != nil {
			return diskHealthRow{}, false
		}
		return diskHealthRow{}, false
	}
	return parseSmartctlJSON(out)
}

func mergeSmart(dst *diskHealthRow, src diskHealthRow) {
	if src.Smart != "" {
		dst.Smart = src.Smart
	}
	if src.Health != "" && src.Health != "unknown" {
		dst.Health = src.Health
	}
	if src.Model != "" {
		dst.Model = src.Model
	}
	if src.Media != "" && src.Media != "unknown" {
		dst.Media = src.Media
	}
	if src.TempC != nil {
		dst.TempC = src.TempC
	}
	if src.WearPercent != nil {
		dst.WearPercent = src.WearPercent
	}
	if src.Reallocated != nil {
		dst.Reallocated = src.Reallocated
	}
	if src.Pending != nil {
		dst.Pending = src.Pending
	}
	if src.MediaErrors != nil {
		dst.MediaErrors = src.MediaErrors
	}
	if src.SparePercent != nil {
		dst.SparePercent = src.SparePercent
	}
	if src.PowerOnHours != nil {
		dst.PowerOnHours = src.PowerOnHours
	}
}
