package store

import (
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/SypherXN/InfoHub/internal/models"
)

const settingSiteConfigPath = "site_config_path"

func DefaultSiteObject() map[string]any {
	return map[string]any{
		"home": map[string]any{
			"label":    "Home",
			"timezone": "auto",
		},
		"work": map[string]any{
			"label": "Work",
		},
		"modules": map[string]any{
			"weather": map[string]any{
				"temperature_unit": "fahrenheit",
			},
			"commute": map[string]any{
				"provider": "auto",
			},
		},
	}
}

func (s *Store) SiteConfigPath() (string, error) {
	var stored string
	err := s.db.QueryRow(`SELECT value FROM app_settings WHERE key=?`, settingSiteConfigPath).Scan(&stored)
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		return "", err
	}
	stored = strings.TrimSpace(stored)
	if stored == "" {
		return filepath.Join(s.dataDir, "site.json"), nil
	}
	if filepath.IsAbs(stored) {
		return filepath.Clean(stored), nil
	}
	if strings.Contains(stored, "..") {
		return "", fmt.Errorf("%w: site config path must not contain ..", ErrConflict)
	}
	return filepath.Join(s.dataDir, stored), nil
}

func (s *Store) ConfiguredSitePath() (string, error) {
	var stored string
	err := s.db.QueryRow(`SELECT value FROM app_settings WHERE key=?`, settingSiteConfigPath).Scan(&stored)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return "", nil
		}
		return "", err
	}
	return stored, nil
}

func (s *Store) SetSiteConfigPath(path string) error {
	path = strings.TrimSpace(path)
	if path != "" && !filepath.IsAbs(path) && strings.Contains(path, "..") {
		return fmt.Errorf("%w: site config path must not contain ..", ErrConflict)
	}
	_, err := s.db.Exec(
		`INSERT INTO app_settings(key, value) VALUES (?,?)
		 ON CONFLICT(key) DO UPDATE SET value=excluded.value`,
		settingSiteConfigPath, path,
	)
	return err
}

func (s *Store) LoadSiteObject() (obj map[string]any, exists bool, err error) {
	path, err := s.SiteConfigPath()
	if err != nil {
		return nil, false, err
	}
	b, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) {
			return DefaultSiteObject(), false, nil
		}
		return nil, false, err
	}
	if err := json.Unmarshal(b, &obj); err != nil {
		return nil, true, fmt.Errorf("site config: %w", err)
	}
	if obj == nil {
		obj = map[string]any{}
	}
	return obj, true, nil
}

func (s *Store) WriteSiteObject(obj map[string]any) error {
	if obj == nil {
		obj = map[string]any{}
	}
	path, err := s.SiteConfigPath()
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	b, err := json.MarshalIndent(obj, "", "  ")
	if err != nil {
		return err
	}
	b = append(b, '\n')
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	if err := os.Rename(tmp, path); err != nil {
		_ = os.Remove(tmp)
		return err
	}
	return nil
}

func (s *Store) SiteConfigView() (models.SiteConfigView, error) {
	path, err := s.SiteConfigPath()
	if err != nil {
		return models.SiteConfigView{}, err
	}
	configured, err := s.ConfiguredSitePath()
	if err != nil {
		return models.SiteConfigView{}, err
	}
	obj, exists, err := s.LoadSiteObject()
	if err != nil {
		return models.SiteConfigView{
			Path:           path,
			ConfiguredPath: configured,
			Exists:         exists,
			Config:         DefaultSiteObject(),
			Error:          err.Error(),
		}, nil
	}
	return models.SiteConfigView{
		Path:           path,
		ConfiguredPath: configured,
		Exists:         exists,
		Config:         obj,
	}, nil
}

func (s *Store) ApplySiteSettings(cfg models.HostModuleConfig) models.HostModuleConfig {
	obj, exists, err := s.LoadSiteObject()
	if err != nil || !exists {
		return cfg
	}
	home := asObject(obj["home"])
	work := asObject(obj["work"])
	moduleExtras := asObject(obj["modules"])
	out := make([]models.ModuleConfigEntry, len(cfg.Modules))
	for i, m := range cfg.Modules {
		site := map[string]any{}
		switch m.ID {
		case "weather":
			copyKey(site, home, "latitude", "latitude")
			copyKey(site, home, "longitude", "longitude")
			copyKey(site, home, "timezone", "timezone")
			copyKey(site, home, "label", "label")
		case "commute":
			copyKey(site, home, "latitude", "origin_latitude")
			copyKey(site, home, "longitude", "origin_longitude")
			copyKey(site, home, "label", "origin_label")
			copyKey(site, work, "latitude", "destination_latitude")
			copyKey(site, work, "longitude", "destination_longitude")
			copyKey(site, work, "label", "destination_label")
		}
		for k, v := range asObject(moduleExtras[m.ID]) {
			if !isEmptyValue(v) {
				site[k] = v
			}
		}
		m.Settings = overlaySettings(site, m.Settings)
		out[i] = m
	}
	cfg.Modules = out
	return cfg
}

func publicModuleEntries(mods []models.ModuleConfigEntry) []models.ModuleConfigEntry {
	out := make([]models.ModuleConfigEntry, len(mods))
	for i, m := range mods {
		out[i] = models.ModuleConfigEntry{
			ID:              m.ID,
			Enabled:         m.Enabled,
			IntervalSeconds: m.IntervalSeconds,
		}
	}
	return out
}

func overlaySettings(site, host map[string]any) map[string]any {
	out := map[string]any{}
	for k, v := range site {
		if !isEmptyValue(v) {
			out[k] = v
		}
	}
	for k, v := range host {
		if !isEmptyValue(v) {
			out[k] = v
		}
	}
	if len(out) == 0 {
		return nil
	}
	return out
}

func copyKey(dst, src map[string]any, from, to string) {
	if src == nil {
		return
	}
	if v, ok := src[from]; ok && !isEmptyValue(v) {
		dst[to] = v
	}
}

func asObject(v any) map[string]any {
	m, _ := v.(map[string]any)
	return m
}

func isEmptyValue(v any) bool {
	if v == nil {
		return true
	}
	s, ok := v.(string)
	return ok && strings.TrimSpace(s) == ""
}
