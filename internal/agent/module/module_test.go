package module_test

import (
	"context"
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/agent/module"
	"github.com/SypherXN/InfoHub/internal/models"
)

func TestValidateManifest(t *testing.T) {
	err := module.ValidateManifest(models.ModuleManifest{
		ID: "bad id", Version: "1.0.0", Name: "x", UIPageID: "x", SchemaVersion: 1, Executable: "run",
	})
	if err == nil {
		t.Fatal("expected invalid id error")
	}
	err = module.ValidateManifest(models.ModuleManifest{
		ID: "fixture", Version: "1.0.0", Name: "Fixture", UIPageID: "fixture", SchemaVersion: 1, Executable: "run.sh",
	})
	if err != nil {
		t.Fatal(err)
	}
}

func TestDiscoverAndRunFixture(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("shell fixture is unix-oriented")
	}
	_, file, _, _ := runtime.Caller(0)
	root := filepath.Join(filepath.Dir(file), "..", "..", "..")
	modulesDir := filepath.Join(root, "modules")
	runPath := filepath.Join(modulesDir, "fixture", "run.sh")
	if err := os.Chmod(runPath, 0o755); err != nil {
		t.Fatal(err)
	}
	found, err := module.Discover(modulesDir)
	if err != nil {
		t.Fatal(err)
	}
	if len(found) == 0 {
		t.Fatal("expected fixture module")
	}
	var fixture *module.Discovered
	for i := range found {
		if found[i].Manifest.ID == "fixture" {
			fixture = &found[i]
			break
		}
	}
	if fixture == nil {
		t.Fatal("fixture not discovered")
	}
	out, err := module.Run(context.Background(), *fixture, module.RunInput{HostID: "h1"}, 5*time.Second, 8192)
	if err != nil {
		t.Fatal(err)
	}
	if out.Quality != "ok" {
		t.Fatalf("quality=%s error=%s", out.Quality, out.Error)
	}
	if out.Data["fixture"] != true {
		t.Fatalf("unexpected data: %#v", out.Data)
	}
}

func TestRunPythonModule(t *testing.T) {
	dir := t.TempDir()
	modDir := filepath.Join(dir, "pyhello")
	if err := os.MkdirAll(modDir, 0o755); err != nil {
		t.Fatal(err)
	}
	script := "#!/usr/bin/env python3\nimport json\nprint(json.dumps({\"quality\":\"ok\",\"data\":{\"hello\":True}}))\n"
	if err := os.WriteFile(filepath.Join(modDir, "run.py"), []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	manifest := `{
  "id":"pyhello","version":"0.0.1","name":"Py","ui_page_id":"pyhello","schema_version":1,
  "executable":"run.py","timeout_seconds":5,"max_output_bytes":1024
}`
	if err := os.WriteFile(filepath.Join(modDir, "module.json"), []byte(manifest), 0o644); err != nil {
		t.Fatal(err)
	}
	found, err := module.Discover(dir)
	if err != nil || len(found) != 1 {
		t.Fatalf("discover: %v %#v", err, found)
	}
	out, err := module.Run(context.Background(), found[0], module.RunInput{HostID: "h1"}, 5*time.Second, 1024)
	if err != nil {
		t.Fatal(err)
	}
	if out.Quality != "ok" {
		t.Fatalf("quality=%s error=%s", out.Quality, out.Error)
	}
	if out.Data["hello"] != true {
		t.Fatalf("unexpected data: %#v", out.Data)
	}
}

func TestRunRejectsLargeOutput(t *testing.T) {
	dir := t.TempDir()
	modDir := filepath.Join(dir, "big")
	if err := os.MkdirAll(modDir, 0o755); err != nil {
		t.Fatal(err)
	}
	script := "#!/bin/sh\npython3 -c 'print(\"{\\\"data\\\":{\\\"x\\\":\\\"\" + (\"a\"*20000) + \"\\\"}}\")'\n"
	if runtime.GOOS == "windows" {
		t.Skip("unix script")
	}
	execPath := filepath.Join(modDir, "run.sh")
	if err := os.WriteFile(execPath, []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	manifest := `{
  "id":"big","version":"0.0.1","name":"Big","ui_page_id":"big","schema_version":1,
  "executable":"run.sh","timeout_seconds":5,"max_output_bytes":1024
}`
	if err := os.WriteFile(filepath.Join(modDir, "module.json"), []byte(manifest), 0o644); err != nil {
		t.Fatal(err)
	}
	found, err := module.Discover(dir)
	if err != nil || len(found) != 1 {
		t.Fatalf("discover: %v %#v", err, found)
	}
	_, err = module.Run(context.Background(), found[0], module.RunInput{}, 5*time.Second, 1024)
	if err == nil {
		t.Fatal("expected size error")
	}
}
