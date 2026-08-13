-- InfoHub SQLite schema v1
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    host_id TEXT,
    role TEXT NOT NULL CHECK(role IN ('agent', 'kiosk', 'admin')),
    credential_hash TEXT NOT NULL,
    hostname TEXT,
    os TEXT,
    arch TEXT,
    agent_version TEXT,
    label TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL,
    last_seen_at TEXT
);

CREATE TABLE IF NOT EXISTS hosts (
    id TEXT PRIMARY KEY,
    hostname TEXT NOT NULL,
    os TEXT,
    arch TEXT,
    agent_version TEXT,
    boot_id TEXT,
    last_sequence INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    last_seen_at TEXT
);

CREATE TABLE IF NOT EXISTS enrollment_tokens (
    token_hash TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK(role IN ('agent', 'kiosk')),
    label TEXT,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS latest_metrics (
    host_id TEXT NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT,
    labels_json TEXT,
    observed_at TEXT NOT NULL,
    PRIMARY KEY (host_id, name),
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS metric_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT,
    labels_json TEXT,
    observed_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_metric_samples_host_name_time
    ON metric_samples(host_id, name, observed_at);

CREATE TABLE IF NOT EXISTS host_state (
    host_id TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS installed_modules (
    host_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    version TEXT NOT NULL,
    name TEXT NOT NULL,
    ui_page_id TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    description TEXT,
    reported_at TEXT NOT NULL,
    PRIMARY KEY (host_id, module_id),
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS host_module_config (
    host_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    interval_seconds INTEGER,
    settings_json TEXT,
    PRIMARY KEY (host_id, module_id),
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS host_config_revision (
    host_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS module_data (
    host_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    data_json TEXT NOT NULL,
    quality TEXT NOT NULL DEFAULT 'ok',
    error TEXT,
    observed_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    PRIMARY KEY (host_id, module_id),
    FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    host_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_tokens (
    id TEXT PRIMARY KEY,
    credential_hash TEXT NOT NULL,
    label TEXT,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, datetime('now'));
