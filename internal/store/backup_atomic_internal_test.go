package store

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestBackupSiteConfigFailedReplacementPreservesPreviousBackup(t *testing.T) {
	cases := []struct {
		name   string
		break_ func() (restore func())
	}{
		{"sync fails", func() func() {
			orig := atomicSync
			atomicSync = func(*os.File) error { return errors.New("injected sync failure") }
			return func() { atomicSync = orig }
		}},
		{"rename fails", func() func() {
			orig := atomicRename
			atomicRename = func(string, string) error { return errors.New("injected rename failure") }
			return func() { atomicRename = orig }
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			st := openCheckpointTestStore(t)
			now := time.Date(2026, 8, 13, 18, 0, 0, 0, time.UTC)
			sitePath := filepath.Join(st.dataDir, "site.json")
			backup := filepath.Join(st.backupDir(), "site-2026-08-13.json")
			if err := os.MkdirAll(st.backupDir(), 0o755); err != nil {
				t.Fatal(err)
			}

			// A good backup for today already exists.
			if err := os.WriteFile(sitePath, []byte(`{"v":1}`), 0o600); err != nil {
				t.Fatal(err)
			}
			if err := st.backupSiteConfig(now); err != nil {
				t.Fatal(err)
			}
			if b, _ := os.ReadFile(backup); string(b) != `{"v":1}` {
				t.Fatalf("initial backup content %q", b)
			}

			// The replacement fails partway; the previous backup must be intact.
			if err := os.WriteFile(sitePath, []byte(`{"v":2,"longer":"payload"}`), 0o600); err != nil {
				t.Fatal(err)
			}
			restore := tc.break_()
			err := st.backupSiteConfig(now)
			restore()
			if err == nil {
				t.Fatal("expected backupSiteConfig to fail")
			}
			if b, rerr := os.ReadFile(backup); rerr != nil || string(b) != `{"v":1}` {
				t.Fatalf("previous backup damaged by failed replacement: %q, %v", b, rerr)
			}
			entries, _ := os.ReadDir(st.backupDir())
			for _, e := range entries {
				if strings.HasSuffix(e.Name(), ".tmp") {
					t.Fatalf("temp file %q left behind after failure", e.Name())
				}
			}

			// A later successful run replaces it atomically.
			if err := st.backupSiteConfig(now); err != nil {
				t.Fatal(err)
			}
			if b, _ := os.ReadFile(backup); string(b) != `{"v":2,"longer":"payload"}` {
				t.Fatalf("replacement content %q", b)
			}
		})
	}
}

func TestAtomicWriteTempNameMatchesSweepPattern(t *testing.T) {
	dir := t.TempDir()
	var seen string
	orig := atomicRename
	atomicRename = func(oldpath, newpath string) error {
		seen = filepath.Base(oldpath)
		return orig(oldpath, newpath)
	}
	defer func() { atomicRename = orig }()
	if err := atomicWriteFile(dir, "x.json", []byte("x")); err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(seen, ".infohub-") || !strings.HasSuffix(seen, ".tmp") {
		t.Fatalf("temp name %q does not match the .infohub-*.tmp sweep pattern", seen)
	}
}
