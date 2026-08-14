package store

import (
	"embed"
	"io/fs"
	"sort"
	"strings"
)

//go:embed migrations/*.sql
var migrationFS embed.FS

func DefaultMigrationSQL() (string, error) {
	entries, err := fs.ReadDir(migrationFS, "migrations")
	if err != nil {
		return "", err
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].Name() < entries[j].Name() })
	var b strings.Builder
	for _, e := range entries {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ".sql") {
			continue
		}
		data, err := migrationFS.ReadFile("migrations/" + e.Name())
		if err != nil {
			return "", err
		}
		b.WriteString(string(data))
		b.WriteByte('\n')
	}
	return b.String(), nil
}
