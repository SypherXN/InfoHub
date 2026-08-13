package config

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"time"
)

type APIConfig struct {
	ListenAddr       string        `json:"listen_addr"`
	DataDir          string        `json:"data_dir"`
	AdminToken       string        `json:"admin_token"`
	StaleAfter       time.Duration `json:"-"`
	StaleAfterSec    int           `json:"stale_after_seconds"`
	RetentionDays    int           `json:"retention_days"`
	RetentionEverySec int          `json:"retention_every_seconds"`
	WebDir           string        `json:"web_dir"`
}

type AgentConfig struct {
	APIURL           string `json:"api_url"`
	DataDir          string `json:"data_dir"`
	ModulesDir       string `json:"modules_dir"`
	IntervalSeconds  int    `json:"interval_seconds"`
	EnrollmentToken  string `json:"enrollment_token,omitempty"`
	HostnameOverride string `json:"hostname_override,omitempty"`
}

func DefaultAPI() APIConfig {
	return APIConfig{
		ListenAddr:        ":8080",
		DataDir:           "./data",
		StaleAfterSec:     120,
		RetentionDays:     7,
		RetentionEverySec: 3600,
		WebDir:            "",
	}
}

func DefaultAgent() AgentConfig {
	return AgentConfig{
		APIURL:          "http://127.0.0.1:8080/api/v1",
		DataDir:         "./agent-data",
		ModulesDir:      "./modules",
		IntervalSeconds: 30,
	}
}

func LoadAPI(path string) (APIConfig, error) {
	cfg := DefaultAPI()
	if path != "" {
		if err := loadJSON(path, &cfg); err != nil && !os.IsNotExist(err) {
			return cfg, err
		}
	}
	if v := os.Getenv("INFOHUB_LISTEN"); v != "" {
		cfg.ListenAddr = v
	}
	if v := os.Getenv("INFOHUB_DATA_DIR"); v != "" {
		cfg.DataDir = v
	}
	if v := os.Getenv("INFOHUB_ADMIN_TOKEN"); v != "" {
		cfg.AdminToken = v
	}
	if v := os.Getenv("INFOHUB_WEB_DIR"); v != "" {
		cfg.WebDir = v
	}
	if v := os.Getenv("INFOHUB_STALE_AFTER_SECONDS"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil {
			return cfg, fmt.Errorf("INFOHUB_STALE_AFTER_SECONDS: %w", err)
		}
		cfg.StaleAfterSec = n
	}
	cfg.StaleAfter = time.Duration(cfg.StaleAfterSec) * time.Second
	if cfg.AdminToken == "" {
		return cfg, fmt.Errorf("admin token required (INFOHUB_ADMIN_TOKEN or config)")
	}
	return cfg, nil
}

func LoadAgent(path string) (AgentConfig, error) {
	cfg := DefaultAgent()
	if path != "" {
		if err := loadJSON(path, &cfg); err != nil && !os.IsNotExist(err) {
			return cfg, err
		}
	}
	if v := os.Getenv("INFOHUB_API_URL"); v != "" {
		cfg.APIURL = v
	}
	if v := os.Getenv("INFOHUB_AGENT_DATA_DIR"); v != "" {
		cfg.DataDir = v
	}
	if v := os.Getenv("INFOHUB_MODULES_DIR"); v != "" {
		cfg.ModulesDir = v
	}
	if v := os.Getenv("INFOHUB_ENROLLMENT_TOKEN"); v != "" {
		cfg.EnrollmentToken = v
	}
	if v := os.Getenv("INFOHUB_INTERVAL_SECONDS"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil {
			return cfg, fmt.Errorf("INFOHUB_INTERVAL_SECONDS: %w", err)
		}
		cfg.IntervalSeconds = n
	}
	return cfg, nil
}

func loadJSON(path string, dest any) error {
	b, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	return json.Unmarshal(b, dest)
}

func SaveJSON(path string, v any) error {
	b, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, b, 0o600)
}
