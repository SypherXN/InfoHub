package models

import "time"

const SchemaVersion = 1

type Role string

const (
	RoleAgent Role = "agent"
	RoleKiosk Role = "kiosk"
	RoleAdmin Role = "admin"
)

type APIError struct {
	Error string `json:"error"`
	Code  string `json:"code"`
}

type EnrollRequest struct {
	Token        string `json:"token"`
	Hostname     string `json:"hostname"`
	OS           string `json:"os"`
	Arch         string `json:"arch"`
	AgentVersion string `json:"agent_version"`
	Role         Role   `json:"role"`
}

type EnrollResponse struct {
	DeviceID   string `json:"device_id"`
	HostID     string `json:"host_id,omitempty"`
	Credential string `json:"credential"`
	Role       Role   `json:"role"`
}

type Heartbeat struct {
	ObservedAt   time.Time `json:"observed_at"`
	AgentVersion string    `json:"agent_version"`
	BootID       string    `json:"boot_id,omitempty"`
	Sequence     int64     `json:"sequence,omitempty"`
}

type MetricPoint struct {
	Name       string            `json:"name"`
	Value      float64           `json:"value"`
	Unit       string            `json:"unit,omitempty"`
	Labels     map[string]string `json:"labels,omitempty"`
	ObservedAt time.Time         `json:"observed_at"`
}

type MetricBatch struct {
	IdempotencyKey string         `json:"idempotency_key"`
	Metrics        []MetricPoint  `json:"metrics"`
	State          map[string]any `json:"state,omitempty"`
}

type ModuleInventoryItem struct {
	ID            string `json:"id"`
	Version       string `json:"version"`
	Name          string `json:"name"`
	UIPageID      string `json:"ui_page_id"`
	SchemaVersion int    `json:"schema_version"`
	Description   string `json:"description,omitempty"`
}

type ModuleInventory struct {
	Modules []ModuleInventoryItem `json:"modules"`
}

type ModuleConfigEntry struct {
	ID              string         `json:"id"`
	Enabled         bool           `json:"enabled"`
	IntervalSeconds *int           `json:"interval_seconds,omitempty"`
	Settings        map[string]any `json:"settings,omitempty"`
}

type HostModuleConfig struct {
	HostID    string                `json:"host_id"`
	Revision  int                   `json:"revision"`
	Modules   []ModuleConfigEntry   `json:"modules"`
	Installed []ModuleInventoryItem `json:"installed"`
}

type UpdateHostModuleConfig struct {
	Modules []ModuleConfigEntry `json:"modules"`
}

type ModuleDataPayload struct {
	ModuleID      string         `json:"module_id"`
	SchemaVersion int            `json:"schema_version"`
	ObservedAt    time.Time      `json:"observed_at"`
	Data          map[string]any `json:"data"`
	Quality       string         `json:"quality,omitempty"`
	Error         string         `json:"error,omitempty"`
}

type HostSummary struct {
	ID           string                    `json:"id"`
	Hostname     string                    `json:"hostname"`
	OS           string                    `json:"os,omitempty"`
	Arch         string                    `json:"arch,omitempty"`
	AgentVersion string                    `json:"agent_version,omitempty"`
	LastSeenAt   time.Time                 `json:"last_seen_at"`
	Stale        bool                      `json:"stale"`
	Latest       map[string]any            `json:"latest,omitempty"`
	Modules      []ModuleConfigEntry       `json:"modules,omitempty"`
	ModuleData   map[string]ModuleDataView `json:"module_data,omitempty"`
}

type ModuleDataView struct {
	SchemaVersion int            `json:"schema_version"`
	Data          map[string]any `json:"data"`
	Quality       string         `json:"quality"`
	Error         string         `json:"error,omitempty"`
	ObservedAt    time.Time      `json:"observed_at"`
	Stale         bool           `json:"stale"`
}

type DashboardPage struct {
	ID       string `json:"id"`
	Kind     string `json:"kind"` // core | module
	Title    string `json:"title"`
	ModuleID string `json:"module_id,omitempty"`
	UIPageID string `json:"ui_page_id,omitempty"`
}

type Dashboard struct {
	GeneratedAt time.Time       `json:"generated_at"`
	Hosts       []HostSummary   `json:"hosts"`
	Pages       []DashboardPage `json:"pages"`
	ModuleData  map[string]any  `json:"module_data,omitempty"`
	Backup      DBBackupStatus  `json:"backup"`
}

type SiteConfigView struct {
	Path           string         `json:"path"`
	ConfiguredPath string         `json:"configured_path"`
	Exists         bool           `json:"exists"`
	Config         map[string]any `json:"config"`
	Error          string         `json:"error,omitempty"`
}

type SiteConfigUpdate struct {
	Path   *string        `json:"path"`
	Config map[string]any `json:"config"`
}

type DBBackupStatus struct {
	Found     bool       `json:"found"`
	NewestAt  *time.Time `json:"newest_at,omitempty"`
	Filename  string     `json:"filename,omitempty"`
	AgeHours  *float64   `json:"age_hours,omitempty"`
	SizeBytes int64      `json:"size_bytes,omitempty"`
	Stale     bool       `json:"stale"`
	KeepDays  int        `json:"keep_days"`
	Count     int        `json:"count"`
	Error     string     `json:"error,omitempty"`
}

type HistorySample struct {
	ObservedAt time.Time `json:"observed_at"`
	Value      float64   `json:"value"`
}

type HistoryResponse struct {
	HostID  string          `json:"host_id"`
	Metric  string          `json:"metric"`
	Samples []HistorySample `json:"samples"`
}

type CreateEnrollmentTokenRequest struct {
	Role       Role   `json:"role"`
	Label      string `json:"label,omitempty"`
	TTLMinutes int    `json:"ttl_minutes,omitempty"`
}

type EnrollmentToken struct {
	Token     string    `json:"token"`
	Role      Role      `json:"role"`
	ExpiresAt time.Time `json:"expires_at"`
	Label     string    `json:"label,omitempty"`
}

type PairingCreateRequest struct {
	Hostname     string `json:"hostname"`
	OS           string `json:"os"`
	Arch         string `json:"arch"`
	AgentVersion string `json:"agent_version"`
}

type PairingCreateResponse struct {
	RequestID        string    `json:"request_id"`
	ClaimToken       string    `json:"claim_token"`
	Code             string    `json:"code"`
	ExpiresAt        time.Time `json:"expires_at"`
	PollAfterSeconds int       `json:"poll_after_seconds"`
}

type PairingPollRequest struct {
	RequestID  string `json:"request_id"`
	ClaimToken string `json:"claim_token"`
}

type PairingPollResponse struct {
	Status     string `json:"status"`
	DeviceID   string `json:"device_id,omitempty"`
	Credential string `json:"credential,omitempty"`
	Role       Role   `json:"role,omitempty"`
}

type PairingApproveRequest struct {
	Code string `json:"code"`
}

type PairingApproveResponse struct {
	RequestID string `json:"request_id"`
	Hostname  string `json:"hostname"`
	Role      Role   `json:"role"`
	DeviceID  string `json:"device_id"`
	Status    string `json:"status"`
}

type PairingRequestSummary struct {
	ID        string    `json:"id"`
	Hostname  string    `json:"hostname"`
	OS        string    `json:"os,omitempty"`
	Arch      string    `json:"arch,omitempty"`
	Status    string    `json:"status"`
	CreatedAt time.Time `json:"created_at"`
	ExpiresAt time.Time `json:"expires_at"`
}

// ModuleManifest is the on-disk module.json consumed by the agent.
type ModuleManifest struct {
	ID                     string   `json:"id"`
	Version                string   `json:"version"`
	Name                   string   `json:"name"`
	Description            string   `json:"description,omitempty"`
	UIPageID               string   `json:"ui_page_id"`
	SchemaVersion          int      `json:"schema_version"`
	Executable             string   `json:"executable"`
	DefaultIntervalSeconds int      `json:"default_interval_seconds"`
	TimeoutSeconds         int      `json:"timeout_seconds"`
	MaxOutputBytes         int      `json:"max_output_bytes"`
	Capabilities           []string `json:"capabilities"`
}

type ModuleOutput struct {
	Data    map[string]any `json:"data"`
	Quality string         `json:"quality,omitempty"`
	Error   string         `json:"error,omitempty"`
	Metrics []MetricPoint  `json:"metrics,omitempty"`
}
