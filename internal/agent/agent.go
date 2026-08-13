package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"math/rand"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/agent/collector"
	"github.com/SypherXN/InfoHub/internal/agent/module"
	"github.com/SypherXN/InfoHub/internal/config"
	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/google/uuid"
)

const AgentVersion = "0.1.0"

type identity struct {
	DeviceID   string `json:"device_id"`
	HostID     string `json:"host_id"`
	Credential string `json:"credential"`
	Role       string `json:"role"`
}

type pendingBatch struct {
	Batch models.MetricBatch `json:"batch"`
}

type Agent struct {
	cfg    config.AgentConfig
	log    *slog.Logger
	client *http.Client
	id     identity

	mu           sync.Mutex
	configRev    int
	enabled      map[string]models.ModuleConfigEntry
	discovered   []module.Discovered
	lastModuleAt map[string]time.Time
	sequence     int64
	bootID       string
}

func New(cfg config.AgentConfig, log *slog.Logger) *Agent {
	return &Agent{
		cfg: cfg,
		log: log,
		client: &http.Client{
			Timeout: 20 * time.Second,
		},
		enabled:      map[string]models.ModuleConfigEntry{},
		lastModuleAt: map[string]time.Time{},
		bootID:       uuid.NewString(),
	}
}

func (a *Agent) Run(ctx context.Context) error {
	if err := os.MkdirAll(a.cfg.DataDir, 0o755); err != nil {
		return err
	}
	if err := a.ensureEnrolled(ctx); err != nil {
		return err
	}
	if err := a.refreshModules(ctx); err != nil {
		a.log.Warn("initial module discovery failed", "err", err)
	}
	if err := a.pullConfig(ctx); err != nil {
		a.log.Warn("initial config pull failed", "err", err)
	}

	interval := time.Duration(a.cfg.IntervalSeconds) * time.Second
	if interval < time.Second {
		interval = 30 * time.Second
	}

	// Immediate collect
	a.tick(ctx)

	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	configTicker := time.NewTicker(60 * time.Second)
	defer configTicker.Stop()

	for {
		select {
		case <-ctx.Done():
			return nil
		case <-ticker.C:
			// Jitter up to 20% of interval to reduce synchronized load.
			jitterMax := int64(interval / 5)
			if jitterMax < 1 {
				jitterMax = 1
			}
			jitter := time.Duration(rand.Int63n(jitterMax))
			timer := time.NewTimer(jitter)
			select {
			case <-ctx.Done():
				timer.Stop()
				return nil
			case <-timer.C:
				a.tick(ctx)
			}
		case <-configTicker.C:
			_ = a.refreshModules(ctx)
			_ = a.pullConfig(ctx)
		}
	}
}

func (a *Agent) tick(ctx context.Context) {
	now := time.Now().UTC()
	a.sequence++
	_ = a.postJSON(ctx, "/agent/heartbeat", models.Heartbeat{
		ObservedAt:   now,
		AgentVersion: AgentVersion,
		BootID:       a.bootID,
		Sequence:     a.sequence,
	})
	_ = a.pullConfig(ctx)

	snap, err := collector.Collect(now)
	if err != nil {
		a.log.Error("collect failed", "err", err)
	} else {
		batch := models.MetricBatch{
			IdempotencyKey: uuid.NewString(),
			Metrics:        snap.Metrics,
			State:          snap.State,
		}
		if err := a.postJSON(ctx, "/agent/metrics", batch); err != nil {
			a.log.Warn("metrics upload failed, spooling latest batch", "err", err)
			_ = a.savePending(batch)
		} else {
			_ = a.clearPending()
		}
	}

	// Retry pending if any and online
	if pending, ok := a.loadPending(); ok {
		if err := a.postJSON(ctx, "/agent/metrics", pending.Batch); err == nil {
			_ = a.clearPending()
		}
	}

	a.runEnabledModules(ctx, now)
}

func (a *Agent) ensureEnrolled(ctx context.Context) error {
	path := filepath.Join(a.cfg.DataDir, "identity.json")
	b, err := os.ReadFile(path)
	if err == nil {
		if err := json.Unmarshal(b, &a.id); err == nil && a.id.Credential != "" {
			return nil
		}
	}
	if a.cfg.EnrollmentToken == "" {
		return fmt.Errorf("not enrolled and INFOHUB_ENROLLMENT_TOKEN / enrollment_token missing")
	}
	hostname, _ := os.Hostname()
	if a.cfg.HostnameOverride != "" {
		hostname = a.cfg.HostnameOverride
	}
	req := models.EnrollRequest{
		Token:        a.cfg.EnrollmentToken,
		Hostname:     hostname,
		OS:           runtime.GOOS,
		Arch:         runtime.GOARCH,
		AgentVersion: AgentVersion,
		Role:         models.RoleAgent,
	}
	var resp models.EnrollResponse
	if err := a.postJSONUnauth(ctx, "/enroll", req, &resp); err != nil {
		return fmt.Errorf("enroll: %w", err)
	}
	a.id = identity{DeviceID: resp.DeviceID, HostID: resp.HostID, Credential: resp.Credential, Role: string(resp.Role)}
	return config.SaveJSON(path, a.id)
}

func (a *Agent) refreshModules(ctx context.Context) error {
	discovered, err := module.Discover(a.cfg.ModulesDir)
	if err != nil {
		return err
	}
	a.mu.Lock()
	a.discovered = discovered
	a.mu.Unlock()
	inv := module.ToInventory(discovered)
	return a.postJSON(ctx, "/agent/modules", inv)
}

func (a *Agent) pullConfig(ctx context.Context) error {
	var cfg models.HostModuleConfig
	if err := a.getJSON(ctx, "/agent/config", &cfg); err != nil {
		return err
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	if cfg.Revision != a.configRev {
		enabledIDs := make([]string, 0)
		for _, m := range cfg.Modules {
			if m.Enabled {
				enabledIDs = append(enabledIDs, m.ID)
			}
		}
		a.log.Info("module config updated", "revision", cfg.Revision, "enabled", enabledIDs)
	}
	a.configRev = cfg.Revision
	a.enabled = map[string]models.ModuleConfigEntry{}
	for _, m := range cfg.Modules {
		a.enabled[m.ID] = m
	}
	return nil
}

func (a *Agent) runEnabledModules(ctx context.Context, now time.Time) {
	a.mu.Lock()
	discovered := append([]module.Discovered(nil), a.discovered...)
	enabled := map[string]models.ModuleConfigEntry{}
	for k, v := range a.enabled {
		enabled[k] = v
	}
	last := map[string]time.Time{}
	for k, v := range a.lastModuleAt {
		last[k] = v
	}
	a.mu.Unlock()

	for _, d := range discovered {
		cfg, ok := enabled[d.Manifest.ID]
		if !ok || !cfg.Enabled {
			continue
		}
		interval := d.Manifest.DefaultIntervalSeconds
		if cfg.IntervalSeconds != nil && *cfg.IntervalSeconds > 0 {
			interval = *cfg.IntervalSeconds
		}
		if t, ok := last[d.Manifest.ID]; ok && now.Sub(t) < time.Duration(interval)*time.Second {
			continue
		}
		out, err := module.Run(ctx, d, module.RunInput{HostID: a.id.HostID, Settings: cfg.Settings}, 0, 0)
		quality := out.Quality
		errText := out.Error
		if err != nil && errText == "" {
			errText = err.Error()
			quality = "error"
		}
		a.log.Debug("module ran", "module", d.Manifest.ID, "quality", quality, "err", errText)
		payload := models.ModuleDataPayload{
			ModuleID:      d.Manifest.ID,
			SchemaVersion: d.Manifest.SchemaVersion,
			ObservedAt:    now,
			Data:          out.Data,
			Quality:       quality,
			Error:         errText,
		}
		if err := a.postJSON(ctx, "/agent/module-data", payload); err != nil {
			a.log.Warn("module data upload failed", "module", d.Manifest.ID, "err", err)
		}
		a.mu.Lock()
		a.lastModuleAt[d.Manifest.ID] = now
		a.mu.Unlock()
	}
}

func (a *Agent) pendingPath() string {
	return filepath.Join(a.cfg.DataDir, "pending_metrics.json")
}

func (a *Agent) savePending(batch models.MetricBatch) error {
	return config.SaveJSON(a.pendingPath(), pendingBatch{Batch: batch})
}

func (a *Agent) clearPending() error {
	return os.Remove(a.pendingPath())
}

func (a *Agent) loadPending() (pendingBatch, bool) {
	b, err := os.ReadFile(a.pendingPath())
	if err != nil {
		return pendingBatch{}, false
	}
	var p pendingBatch
	if err := json.Unmarshal(b, &p); err != nil {
		return pendingBatch{}, false
	}
	return p, true
}

func (a *Agent) postJSON(ctx context.Context, path string, body any) error {
	return a.doJSON(ctx, http.MethodPost, path, body, nil, true)
}

func (a *Agent) postJSONUnauth(ctx context.Context, path string, body any, dest any) error {
	return a.doJSON(ctx, http.MethodPost, path, body, dest, false)
}

func (a *Agent) getJSON(ctx context.Context, path string, dest any) error {
	return a.doJSON(ctx, http.MethodGet, path, nil, dest, true)
}

func (a *Agent) doJSON(ctx context.Context, method, path string, body, dest any, auth bool) error {
	var reader io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return err
		}
		reader = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, a.cfg.APIURL+path, reader)
	if err != nil {
		return err
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if auth {
		req.Header.Set("Authorization", "Bearer "+a.id.Credential)
	}
	resp, err := a.client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	respBody, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode >= 300 {
		return fmt.Errorf("%s %s: status %d: %s", method, path, resp.StatusCode, string(respBody))
	}
	if dest != nil && len(respBody) > 0 {
		return json.Unmarshal(respBody, dest)
	}
	return nil
}
