package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

func main() {
	self, err := os.Executable()
	if err != nil {
		fmt.Fprintf(os.Stderr, "executable: %v\n", err)
		os.Exit(1)
	}
	dir := filepath.Dir(self)
	script := filepath.Join(dir, "run.py")
	py := findPython()
	if py == "" {
		fmt.Fprintf(os.Stderr, "python not found\n")
		os.Exit(1)
	}
	cmd := exec.Command(py, "-u", script)
	cmd.Dir = dir
	cmd.Stdin = os.Stdin
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	cmd.Env = windowsEnv(dir)
	if err := cmd.Run(); err != nil {
		if ee, ok := err.(*exec.ExitError); ok {
			os.Exit(ee.ExitCode())
		}
		fmt.Fprintf(os.Stderr, "%v\n", err)
		os.Exit(1)
	}
}

func windowsEnv(dir string) []string {
	windir := `C:\Windows`
	path := strings.Join([]string{
		`C:\Windows\System32`,
		`C:\Windows`,
		`C:\Windows\System32\Wbem`,
		`C:\Python314`,
		`C:\Python314\Scripts`,
		dir,
	}, ";")
	return []string{
		"SystemRoot=" + windir,
		"WINDIR=" + windir,
		"SystemDrive=C:",
		"ComSpec=" + windir + `\System32\cmd.exe`,
		"PATH=" + path,
		"PATHEXT=.COM;.EXE;.BAT;.CMD;.PY",
		"TEMP=" + dir,
		"TMP=" + dir,
		"HOME=" + dir,
		"USERPROFILE=" + dir,
		"APPDATA=" + dir,
		"LOCALAPPDATA=" + dir,
		"INFOHUB_MODULE_ID=speedtest",
		"PYTHONUTF8=1",
	}
}

func findPython() string {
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
	for _, name := range []string{"python", "python3"} {
		if p, err := exec.LookPath(name); err == nil {
			return p
		}
	}
	return ""
}
