#!/usr/bin/env bash
# Example/fixture module used in tests and local demos.
# Reads JSON from stdin, writes ModuleOutput JSON to stdout.
set -euo pipefail
# Consume stdin (settings) but ignore for the fixture.
cat >/dev/null || true
hostname=$(hostname 2>/dev/null || echo unknown)
cat <<EOF
{
  "quality": "ok",
  "data": {
    "fixture": true,
    "message": "InfoHub fixture module is healthy",
    "hostname": "${hostname}"
  }
}
EOF
