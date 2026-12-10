package store_test

import (
	"bytes"
	"context"
	"errors"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/store"
)

func TestBackupNowContextCancelledPublishesNothing(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	st, err := store.Open(dir, time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	err = st.BackupNowContext(ctx, time.Date(2026, 8, 13, 18, 0, 0, 0, time.UTC))
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("expected context.Canceled, got %v", err)
	}
	entries, _ := os.ReadDir(filepath.Join(dir, "backups"))
	for _, e := range entries {
		t.Fatalf("cancelled backup left %q behind", e.Name())
	}
	if _, err := st.RetainContext(ctx, time.Hour); !errors.Is(err, context.Canceled) {
		t.Fatalf("expected RetainContext to return context.Canceled, got %v", err)
	}
}

func TestDBBackupKeepsSevenDays(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	st, err := store.Open(dir, time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	now := time.Date(2026, 8, 13, 18, 0, 0, 0, time.UTC)
	if err := st.BackupNow(now); err != nil {
		t.Fatal(err)
	}
	today := filepath.Join(dir, "backups", "infohub-2026-08-13.db")
	info, err := os.Stat(today)
	if err != nil {
		t.Fatal(err)
	}
	if info.Size() < 1024 {
		t.Fatalf("backup too small: %d", info.Size())
	}

	old := filepath.Join(dir, "backups", "infohub-2026-08-05.db")
	if err := os.WriteFile(old, []byte("old"), 0o644); err != nil {
		t.Fatal(err)
	}
	keep := filepath.Join(dir, "backups", "infohub-2026-08-07.db")
	if err := os.WriteFile(keep, []byte("keep"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := st.BackupNow(now); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(old); !os.IsNotExist(err) {
		t.Fatalf("expected 2026-08-05 to be pruned, err=%v", err)
	}
	if _, err := os.Stat(keep); err != nil {
		t.Fatalf("expected 2026-08-07 kept: %v", err)
	}

	status := st.BackupStatus(now)
	if !status.Found || status.Filename != "infohub-2026-08-13.db" || status.Stale || status.KeepDays != 7 || status.Count < 2 {
		t.Fatalf("status %#v", status)
	}
	stale := st.BackupStatus(time.Now().UTC().Add(40 * time.Hour))
	if !stale.Found || !stale.Stale {
		t.Fatalf("expected stale %#v", stale)
	}

	empty, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer empty.Close()
	missing := empty.BackupStatus(now)
	if missing.Found || !missing.Stale || missing.KeepDays != 7 {
		t.Fatalf("missing backup %#v", missing)
	}
}

func TestBackupLogsSiteConfigError(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	st, err := store.Open(dir, time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()

	// Creating a directory at site.json forces os.ReadFile in backupSiteConfig to fail.
	if err := os.Mkdir(filepath.Join(dir, "site.json"), 0o755); err != nil {
		t.Fatal(err)
	}

	var buf bytes.Buffer
	prev := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&buf, nil)))
	defer slog.SetDefault(prev)

	now := time.Date(2026, 8, 13, 18, 0, 0, 0, time.UTC)
	if err := st.BackupNow(now); err != nil {
		t.Fatalf("DB backup should still succeed when site.json read fails: %v", err)
	}
	logged := buf.String()
	if !strings.Contains(logged, "backup site config") || !strings.Contains(logged, "err=") {
		t.Fatalf("expected backupSiteConfig error to be logged, got %q", logged)
	}
}
