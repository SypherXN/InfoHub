package service

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/SypherXN/InfoHub/internal/config"
)

const serviceName = "infohub-agent"

func Install(cfg config.AgentConfig, cfgPath string) error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	exe, err = filepath.Abs(exe)
	if err != nil {
		return err
	}
	if cfgPath == "" {
		cfgPath = filepath.Join(cfg.DataDir, "config.json")
		_ = os.MkdirAll(cfg.DataDir, 0o755)
		_ = config.SaveJSON(cfgPath, cfg)
	}
	switch runtime.GOOS {
	case "linux":
		return installLinux(exe, cfgPath)
	case "windows":
		return installWindows(exe, cfgPath)
	default:
		return fmt.Errorf("service install not supported on %s", runtime.GOOS)
	}
}

func Uninstall() error {
	switch runtime.GOOS {
	case "linux":
		_ = exec.Command("systemctl", "--user", "disable", "--now", serviceName+".service").Run()
		unit := filepath.Join(os.Getenv("HOME"), ".config/systemd/user", serviceName+".service")
		return os.Remove(unit)
	case "windows":
		return exec.Command("sc.exe", "delete", serviceName).Run()
	default:
		return fmt.Errorf("service uninstall not supported on %s", runtime.GOOS)
	}
}

func installLinux(exe, cfgPath string) error {
	dir := filepath.Join(os.Getenv("HOME"), ".config/systemd/user")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	unit := fmt.Sprintf(`[Unit]
Description=InfoHub Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=%s -config %s
Restart=on-failure
RestartSec=5
Nice=10
CPUQuota=10%%
MemoryMax=64M

[Install]
WantedBy=default.target
`, exe, cfgPath)
	path := filepath.Join(dir, serviceName+".service")
	if err := os.WriteFile(path, []byte(unit), 0o644); err != nil {
		return err
	}
	_ = exec.Command("systemctl", "--user", "daemon-reload").Run()
	return exec.Command("systemctl", "--user", "enable", "--now", serviceName+".service").Run()
}

func installWindows(exe, cfgPath string) error {
	// Prefer sc.exe create for an unprivileged-capable documented install path.
	binPath := fmt.Sprintf(`"%s" -config "%s"`, exe, cfgPath)
	cmd := exec.Command("sc.exe", "create", serviceName, "binPath=", binPath, "start=", "auto")
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("sc create: %w: %s", err, strings.TrimSpace(string(out)))
	}
	_ = exec.Command("sc.exe", "description", serviceName, "InfoHub telemetry agent").Run()
	start := exec.Command("sc.exe", "start", serviceName)
	out, err = start.CombinedOutput()
	if err != nil {
		return fmt.Errorf("sc start: %w: %s", err, strings.TrimSpace(string(out)))
	}
	return nil
}
