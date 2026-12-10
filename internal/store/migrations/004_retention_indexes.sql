-- Indexes for time-based retention deletes
CREATE INDEX IF NOT EXISTS idx_metric_samples_observed_at
    ON metric_samples(observed_at);

CREATE INDEX IF NOT EXISTS idx_idempotency_keys_created_at
    ON idempotency_keys(created_at);

INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (4, datetime('now'));
