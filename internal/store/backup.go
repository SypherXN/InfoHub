package store

import (
	"fmt"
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
	if _, err := s.db.Exec(`VACUUM INTO ` + sqliteLiteral(tmp)); err != nil {
		_ = os.Remove(tmp)
		return fmt.Errorf("vacuum into backup: %w", err)
	}
	if err := os.Rename(tmp, final); err != nil {
		_ = os.Remove(tmp)
		return err
	}
	_ = s.backupSiteConfig(now)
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
	return os.WriteFile(filepath.Join(dir, name), b, 0o600)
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
