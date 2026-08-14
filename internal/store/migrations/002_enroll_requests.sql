-- Kiosk pairing requests: 6-digit codes approved by an admin
CREATE TABLE IF NOT EXISTS enroll_requests (
    id TEXT PRIMARY KEY,
    code_hash TEXT NOT NULL,
    claim_token_hash TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK(role IN ('agent', 'kiosk')),
    hostname TEXT,
    os TEXT,
    arch TEXT,
    agent_version TEXT,
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'denied', 'claimed', 'expired')),
    issued_credential TEXT,
    device_id TEXT,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    approved_at TEXT,
    claimed_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_enroll_requests_pending_code
    ON enroll_requests(code_hash) WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_enroll_requests_status_expires
    ON enroll_requests(status, expires_at);

INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (2, datetime('now'));
