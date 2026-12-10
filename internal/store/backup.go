package store

import (
	"context"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

const (
	BackupKeepDays   = 7
	backupStaleAfter = 36 * time.Hour
	backupDirName    = "backups"
)

var backupNameRe = regexp.MustCompile(`^infohub-(\d{4}-\d{2}-\d{2})\.db$`)

func (s *Store) backupDir() string {
	return filepath.Join(s.dataDir, backupDirName)
}

func sqliteLiteral(path string) string {
	return "'" + strings.ReplaceAll(path, "'", "''") + "'"
}

func backupFilename(day time.Time) string {
	return "infohub-" + day.UTC().Format("2006-01-02") + ".db"
}

func oldestKeepDate(now time.Time) time.Time {
	day := time.Date(now.UTC().Year(), now.UTC().Month(), now.UTC().Day(), 0, 0, 0, 0, time.UTC)
	return day.AddDate(0, 0, -(BackupKeepDays - 1))
}

func parseBackupDate(name string) (time.Time, bool) {
	m := backupNameRe.FindStringSubmatch(name)
	if m == nil {
		return time.Time{}, false
	}
	day, err := time.Parse("2006-01-02", m[1])
	if err != nil {
		return time.Time{}, false
	}
	return time.Date(day.Year(), day.Month(), day.Day(), 0, 0, 0, 0, time.UTC), true
}

func (s *Store) BackupNow(now time.Time) error {
	return s.BackupNowContext(context.Background(), now)
}

// BackupNowContext snapshots the database. Cancelling ctx interrupts the
// VACUUM INTO (the temp file is removed and nothing is published). Once the
// snapshot is complete, publication (rename, site config copy, pruning) is not
// interrupted so a backup is never left half-published.
func (s *Store) BackupNowContext(ctx context.Context, now time.Time) error {
	if s.dataDir == "" {
		return fmt.Errorf("data dir not set")
	}
	dir := s.backupDir()
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return err
	}
	for _, e := range entries {
		if strings.HasPrefix(e.Name(), ".infohub-") && strings.HasSuffix(e.Name(), ".tmp") {
			_ = os.Remove(filepath.Join(dir, e.Name()))
		}
	}

	name := backupFilename(now)
	final := filepath.Join(dir, name)
	tmp := filepath.Join(dir, ".infohub-"+now.UTC().Format("20060102T150405")+".tmp")
	_ = os.Remove(tmp)
	if err := ctx.Err(); err != nil {
		return err
	}
	if _, err := s.db.ExecContext(ctx, `VACUUM INTO `+sqliteLiteral(tmp)); err != nil {
		_ = os.Remove(tmp)
		return fmt.Errorf("vacuum into backup: %w", err)
	}
	if err := os.Rename(tmp, final); err != nil {
		_ = os.Remove(tmp)
		return err
	}
	if err := s.backupSiteConfig(now); err != nil {
		slog.Error("backup site config", "err", err)
	}
	return s.pruneBackups(now)
}

var siteBackupNameRe = regexp.MustCompile(`^site-(\d{4}-\d{2}-\d{2})\.json$`)

func (s *Store) backupSiteConfig(now time.Time) error {
	src, err := s.SiteConfigPath()
	if err != nil {
		return err
	}
	b, err := os.ReadFile(src)
	if err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	dir := s.backupDir()
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	name := "site-" + now.UTC().Format("2006-01-02") + ".json"
	return atomicWriteFile(dir, name, b)
}

// Seams for tests to force a failure partway through an atomic replacement.
var (
	atomicSync   = func(f *os.File) error { return f.Sync() }
	atomicRename = os.Rename
)

// atomicWriteFile writes data to a temp file in dir (named to match the
// .infohub-*.tmp sweep in BackupNowContext), fsyncs and closes it, then renames
// it over dir/name. The existing dir/name is never truncated: on any failure it
// is left intact and the temp file is removed.
// os.CreateTemp creates the file with mode 0600, matching the previous WriteFile perm.
func atomicWriteFile(dir, name string, data []byte) (err error) {
	f, err := os.CreateTemp(dir, ".infohub-site-*.tmp")
	if err != nil {
		return err
	}
	tmp := f.Name()
	defer func() {
		if err != nil {
			_ = f.Close() // no-op error if already closed
			_ = os.Remove(tmp)
		}
	}()
	if _, err = f.Write(data); err != nil {
		return err
	}
	if err = atomicSync(f); err != nil {
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	return atomicRename(tmp, filepath.Join(dir, name))
}

func (s *Store) pruneBackups(now time.Time) error {
	dir := s.backupDir()
	entries, err := os.ReadDir(dir)
	if err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	oldest := oldestKeepDate(now)
	for _, e := range entries {
		if e.IsDir() {
			continue
		}
		day, ok := parseBackupDate(e.Name())
		if !ok {
			m := siteBackupNameRe.FindStringSubmatch(e.Name())
			if m == nil {
				continue
			}
			parsed, err := time.Parse("2006-01-02", m[1])
			if err != nil {
				continue
			}
			day = time.Date(parsed.Year(), parsed.Month(), parsed.Day(), 0, 0, 0, 0, time.UTC)
		}
		if day.Before(oldest) {
			_ = os.Remove(filepath.Join(dir, e.Name()))
		}
	}
	return nil
}

func (s *Store) BackupStatus(now time.Time) models.DBBackupStatus {
	status := models.DBBackupStatus{
		KeepDays: BackupKeepDays,
		Stale:    true,
	}
	dir := s.backupDir()
	entries, err := os.ReadDir(dir)
	if err != nil {
		if !os.IsNotExist(err) {
			status.Error = err.Error()
		}
		return status
	}

	var newestName string
	var newestDay time.Time
	var newestInfo os.FileInfo
	for _, e := range entries {
		if e.IsDir() {
			continue
		}
		day, ok := parseBackupDate(e.Name())
		if !ok {
			continue
		}
		info, err := e.Info()
		if err != nil {
			continue
		}
		status.Count++
		if newestName == "" || day.After(newestDay) || (day.Equal(newestDay) && info.ModTime().After(newestInfo.ModTime())) {
			newestName = e.Name()
			newestDay = day
			newestInfo = info
		}
	}
	if newestName == "" {
		return status
	}
	when := newestInfo.ModTime().UTC()
	age := now.UTC().Sub(when).Hours()
	status.Found = true
	status.NewestAt = &when
	status.Filename = newestName
	status.AgeHours = &age
	status.SizeBytes = newestInfo.Size()
	status.Stale = now.UTC().Sub(when) > backupStaleAfter
	return status
}
