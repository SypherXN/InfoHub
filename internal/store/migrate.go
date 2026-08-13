package store

import (
	"embed"
)

//go:embed migrations/*.sql
var migrationFS embed.FS

func DefaultMigrationSQL() (string, error) {
	b, err := migrationFS.ReadFile("migrations/001_init.sql")
	if err != nil {
		return "", err
	}
	return string(b), nil
}
