-- Site personal-data file path (coordinates, labels). Values live in the file, not in git.
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO app_settings(key, value) VALUES ('site_config_path', '');

INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (3, datetime('now'));
