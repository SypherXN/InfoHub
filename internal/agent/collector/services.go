package collector

import (
	"bufio"
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

var defaultWatchUnits = []string{
	"infohub-agent.service",
	"infohub-api.service",
	"homebot.service",
	"mta-lab-api.service",
	"caddy.service",
	"nginx.service",
	"docker.service",
	"ampinstmgr.service",
	"playit.service",
	"logmein-hamachi.service",
	"webmin.service",
}

var systemdDisplayNames = map[string]string{
	"ampinstmgr.service":      "AMP",
	"playit.service":          "playit",
	"logmein-hamachi.service": "Hamachi",
	"webmin.service":          "Webmin",
}

func collectServices(now time.Time, state map[string]any) []models.MetricPoint {
	units := append([]map[string]any{}, collectSystemdUnits()...)
	units = append(units, collectDockerContainers()...)
	reboot := pendingReboot()
	pending, pendingOK := pendingWindowsUpdates()

	failed := 0
	for _, u := range units {
		if ok, _ := u["ok"].(bool); !ok {
			failed++
		}
	}
	allOK := failed == 0 && !reboot
	svc := map[string]any{
		"ok":             allOK,
		"failed_count":   failed,
		"watched_count":  len(units),
		"pending_reboot": reboot,
		"units":          units,
	}
	if pendingOK {
		svc["pending_updates"] = pending
	}
	state["services"] = svc

	okVal := 0.0
	if allOK {
		okVal = 1
	}
	rebootVal := 0.0
	if reboot {
		rebootVal = 1
	}
	metrics := []models.MetricPoint{
		{Name: "svc.ok", Value: okVal, Unit: "bool", ObservedAt: now},
		{Name: "svc.failed_count", Value: float64(failed), Unit: "count", ObservedAt: now},
		{Name: "svc.pending_reboot", Value: rebootVal, Unit: "bool", ObservedAt: now},
	}
	if pendingOK {
		metrics = append(metrics, models.MetricPoint{
			Name: "svc.pending_updates", Value: float64(pending), Unit: "count", ObservedAt: now,
		})
	}
	return metrics
}

func watchUnitNames() []string {
	raw := strings.TrimSpace(os.Getenv("INFOHUB_WATCH_UNITS"))
	if raw == "" {
		return defaultWatchUnits
	}
	var out []string
	for _, p := range strings.Split(raw, ",") {
		p = strings.TrimSpace(p)
		if p == "" {
			continue
		}
		if !strings.Contains(p, ".") {
			p += ".service"
		}
		out = append(out, p)
	}
	if len(out) == 0 {
		return defaultWatchUnits
	}
	return out
}

func collectSystemdUnits() []map[string]any {
	names := watchUnitNames()
	ctx, cancel := context.WithTimeout(context.Background(), 2500*time.Millisecond)
	defer cancel()
	args := append([]string{"show", "--no-page",
		"--property=Id,LoadState,ActiveState,SubState,NRestarts,Description,UnitFileState"}, names...)
	cmd := exec.CommandContext(ctx, "systemctl", args...)
	out, err := cmd.Output()
	if err != nil {
		return nil
	}
	var units []map[string]any
	for _, block := range parseSystemctlShow(string(out)) {
		if !keepSystemdUnit(block) {
			continue
		}
		id := block["Id"]
		active := block["ActiveState"]
		ok := active == "active"
		restarts, _ := strconv.Atoi(block["NRestarts"])
		sub := block["SubState"]
		detail := firstNonEmpty(sub, block["UnitFileState"])
		// oneshot RemainAfterExit (AMP) is active+exited; don't show that as "exited"
		if ok && sub == "exited" {
			detail = "active"
		}
		entry := map[string]any{
			"id":     strings.TrimSuffix(id, ".service"),
			"name":   systemdUnitName(id, block["Description"]),
			"kind":   "systemd",
			"ok":     ok,
			"active": ok,
			"state":  active,
			"detail": detail,
		}
		if restarts > 0 {
			entry["restarts"] = restarts
		}
		units = append(units, entry)
	}
	return units
}

func systemdUnitName(id, desc string) string {
	if name := systemdDisplayNames[id]; name != "" {
		return name
	}
	return firstNonEmpty(desc, id)
}

func keepSystemdUnit(block map[string]string) bool {
	load := block["LoadState"]
	if load == "" || load == "not-found" || load == "masked" {
		return false
	}
	if strings.TrimSpace(block["Id"]) == "" {
		return false
	}
	if block["UnitFileState"] == "disabled" && block["ActiveState"] != "failed" {
		return false
	}
	return true
}

func parseSystemctlShow(out string) []map[string]string {
	var blocks []map[string]string
	cur := map[string]string{}
	flush := func() {
		if len(cur) == 0 {
			return
		}
		blocks = append(blocks, cur)
		cur = map[string]string{}
	}
	sc := bufio.NewScanner(strings.NewReader(out))
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			flush()
			continue
		}
		k, v, ok := strings.Cut(line, "=")
		if !ok {
			continue
		}
		cur[k] = v
	}
	flush()
	return blocks
}

func collectDockerContainers() []map[string]any {
	ctx, cancel := context.WithTimeout(context.Background(), 2500*time.Millisecond)
	defer cancel()
	cmd := exec.CommandContext(ctx, "docker", "ps", "-a", "--format", "{{json .}}")
	out, err := cmd.Output()
	if err != nil {
		return nil
	}
	var units []map[string]any
	sc := bufio.NewScanner(strings.NewReader(string(out)))
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			continue
		}
		var row struct {
			Names  string `json:"Names"`
			State  string `json:"State"`
			Status string `json:"Status"`
		}
		if err := json.Unmarshal([]byte(line), &row); err != nil {
			continue
		}
		name := strings.TrimPrefix(row.Names, "/")
		if name == "" || skipDockerName(name) {
			continue
		}
		ok := dockerContainerOK(row.State, row.Status)
		units = append(units, map[string]any{
			"id":     name,
			"name":   name,
			"kind":   "docker",
			"ok":     ok,
			"active": strings.EqualFold(row.State, "running"),
			"state":  strings.ToLower(row.State),
			"detail": row.Status,
		})
	}
	return units
}

func dockerContainerOK(state, status string) bool {
	if !strings.EqualFold(strings.TrimSpace(state), "running") {
		return false
	}
	return !strings.Contains(strings.ToLower(status), "unhealthy")
}

func skipDockerName(name string) bool {
	n := strings.ToLower(name)
	return strings.Contains(n, "pause") || strings.HasPrefix(n, "k8s_")
}

func firstNonEmpty(vals ...string) string {
	for _, v := range vals {
		if strings.TrimSpace(v) != "" {
			return v
		}
	}
	return ""
}
