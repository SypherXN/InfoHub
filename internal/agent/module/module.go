package module

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

var idPattern = regexp.MustCompile(`^[a-z][a-z0-9_]*$`)

type Discovered struct {
	Manifest models.ModuleManifest
	Dir      string
	ExecPath string
}

func Discover(modulesDir string) ([]Discovered, error) {
	entries, err := os.ReadDir(modulesDir)
	if err != nil {
		if os.IsNotExist(err) {
			return nil, nil
		}
		return nil, err
	}
	var out []Discovered
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		dir := filepath.Join(modulesDir, e.Name())
		manifestPath := filepath.Join(dir, "module.json")
		b, err := os.ReadFile(manifestPath)
		if err != nil {
			continue
		}
		var m models.ModuleManifest
		if err := json.Unmarshal(b, &m); err != nil {
			continue
		}
		if err := ValidateManifest(m); err != nil {
			continue
		}
		execPath := filepath.Join(dir, m.Executable)
		if !filepath.IsLocal(m.Executable) && filepath.IsAbs(m.Executable) {
			continue
		}
		// Ensure executable stays under module dir.
		rel, err := filepath.Rel(dir, execPath)
		if err != nil || len(rel) >= 2 && rel[:2] == ".." {
			continue
		}
		if _, err := os.Stat(execPath); err != nil {
			continue
		}
		if m.DefaultIntervalSeconds == 0 {
			m.DefaultIntervalSeconds = 60
		}
		if m.TimeoutSeconds == 0 {
			m.TimeoutSeconds = 15
		}
		if m.MaxOutputBytes == 0 {
			m.MaxOutputBytes = 65536
		}
		out = append(out, Discovered{Manifest: m, Dir: dir, ExecPath: execPath})
	}
	return out, nil
}

func ValidateManifest(m models.ModuleManifest) error {
	if !idPattern.MatchString(m.ID) {
		return fmt.Errorf("invalid id")
	}
	if !idPattern.MatchString(m.UIPageID) {
		return fmt.Errorf("invalid ui_page_id")
	}
	if m.Version == "" || m.Name == "" || m.Executable == "" {
		return fmt.Errorf("missing required fields")
	}
	if m.SchemaVersion < 1 {
		return fmt.Errorf("schema_version must be >= 1")
	}
	return nil
}

type RunInput struct {
	HostID   string         `json:"host_id"`
	Settings map[string]any `json:"settings,omitempty"`
}

func Run(ctx context.Context, d Discovered, input RunInput, timeout time.Duration, maxBytes int) (models.ModuleOutput, error) {
	if timeout <= 0 {
		timeout = time.Duration(d.Manifest.TimeoutSeconds) * time.Second
	}
	if maxBytes <= 0 {
		maxBytes = d.Manifest.MaxOutputBytes
	}
	runCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	inBytes, err := json.Marshal(input)
	if err != nil {
		return models.ModuleOutput{}, err
	}

	cmd := commandFor(runCtx, d)
	cmd.Dir = d.Dir
	cmd.Stdin = bytes.NewReader(inBytes)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	cmd.Env = append([]string{
		"PATH=" + modulePath(),
		"HOME=" + d.Dir,
		"INFOHUB_MODULE_ID=" + d.Manifest.ID,
	}, passthroughEnv()...)

	err = cmd.Run()
	outBytes := stdout.Bytes()
	if len(outBytes) > maxBytes {
		return models.ModuleOutput{Quality: "error", Error: "output too large"}, fmt.Errorf("module output exceeds %d bytes", maxBytes)
	}
	if err != nil {
		msg := stderr.String()
		if msg == "" {
			msg = err.Error()
		}
		return models.ModuleOutput{Quality: "error", Error: truncate(msg, 512)}, err
	}
	var out models.ModuleOutput
	if err := json.Unmarshal(outBytes, &out); err != nil {
		return models.ModuleOutput{Quality: "error", Error: "invalid json output"}, err
	}
	if out.Quality == "" {
		out.Quality = "ok"
	}
	if out.Data == nil {
		out.Data = map[string]any{}
	}
	return out, nil
}

func commandFor(ctx context.Context, d Discovered) *exec.Cmd {
	if strings.EqualFold(filepath.Ext(d.ExecPath), ".py") {
		if py := findPython(); py != "" {
			return exec.CommandContext(ctx, py, "-u", d.ExecPath)
		}
	}
	return exec.CommandContext(ctx, d.ExecPath)
}

func findPython() string {
	names := []string{"python3", "python"}
	if runtime.GOOS == "windows" {
		names = []string{"python", "python3"}
	}
	for _, name := range names {
		if p, err := exec.LookPath(name); err == nil {
			return p
		}
	}
	if runtime.GOOS == "windows" {
		for _, p := range []string{
			`C:\Python314\python.exe`,
			`C:\Python313\python.exe`,
			`C:\Python312\python.exe`,
			`C:\Program Files\Python313\python.exe`,
			`C:\Program Files\Python312\python.exe`,
		} {
			if _, err := os.Stat(p); err == nil {
				return p
			}
		}
	}
	return ""
}

func modulePath() string {
	if runtime.GOOS == "windows" {
		path := os.Getenv("PATH")
		extras := []string{`C:\Windows\System32`, `C:\Windows`, `C:\Python314`, `C:\Python313`, `C:\Program Files\Python313`}
		for _, extra := range extras {
			if path == "" {
				path = extra
			} else if !strings.Contains(strings.ToLower(path), strings.ToLower(extra)) {
				path += ";" + extra
			}
		}
		return path
	}
	return "/usr/bin:/bin:/usr/local/bin"
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n]
}

// passthroughEnv copies host env vars that modules may need for local service
// credentials (e.g. RUSTTOOLS_INTERNAL_API_KEY) without exposing the full environment.
func passthroughEnv() []string {
	var out []string
	for _, kv := range os.Environ() {
		switch {
		case strings.HasPrefix(kv, "RUSTTOOLS_"),
			strings.HasPrefix(kv, "EFTTOOLS_"),
			strings.HasPrefix(kv, "HOMEBOT_"),
			strings.HasPrefix(kv, "AMP_"),
			strings.HasPrefix(kv, "PLAYIT_"),
			strings.HasPrefix(kv, "MTALAB_"),
			strings.HasPrefix(kv, "MTA_"),
			strings.HasPrefix(kv, "CYBERPOWER_"),
			strings.HasPrefix(kv, "UPS_"),
			strings.HasPrefix(kv, "WEATHER_"),
			strings.HasPrefix(kv, "COMMUTE_"),
			strings.HasPrefix(kv, "OCI_"),
			strings.HasPrefix(kv, "GOOGLE_MAPS_API_KEY="),
			strings.HasPrefix(kv, "LATENCY_"),
			strings.HasPrefix(kv, "SPEEDTEST_"),
			strings.HasPrefix(kv, "DATABASE_URL="),
			strings.HasPrefix(kv, "INFOHUB_AGENT_"),
			strings.HasPrefix(kv, "INFOHUB_MODULE_"):
			out = append(out, kv)
		}
	}
	return out
}

func ToInventory(items []Discovered) models.ModuleInventory {
	inv := models.ModuleInventory{Modules: []models.ModuleInventoryItem{}}
	for _, d := range items {
		inv.Modules = append(inv.Modules, models.ModuleInventoryItem{
			ID:            d.Manifest.ID,
			Version:       d.Manifest.Version,
			Name:          d.Manifest.Name,
			UIPageID:      d.Manifest.UIPageID,
			SchemaVersion: d.Manifest.SchemaVersion,
			Description:   d.Manifest.Description,
		})
	}
	return inv
}
