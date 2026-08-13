#!/usr/bin/env bash
set -euo pipefail
export PATH="$HOME/.local/go/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

fuser -k 18080/tcp 2>/dev/null || true
# Stop any leftover agents from previous smoke runs without matching this shell.
if [[ -f /tmp/infohub-agent.pid ]]; then kill "$(cat /tmp/infohub-agent.pid)" 2>/dev/null || true; fi
if [[ -f /tmp/infohub-api.pid ]]; then kill "$(cat /tmp/infohub-api.pid)" 2>/dev/null || true; fi
if [[ -f /tmp/agent.pid ]]; then kill "$(cat /tmp/agent.pid)" 2>/dev/null || true; fi
if [[ -f /tmp/api.pid ]]; then kill "$(cat /tmp/api.pid)" 2>/dev/null || true; fi
sleep 0.5
rm -rf /tmp/infohub-smoke
mkdir -p /tmp/infohub-smoke

INFOHUB_ADMIN_TOKEN=smoke-admin \
INFOHUB_DATA_DIR=/tmp/infohub-smoke \
INFOHUB_LISTEN=127.0.0.1:18080 \
INFOHUB_WEB_DIR="$ROOT/web/dist" \
  "$ROOT/bin/infohub-api" >/tmp/infohub-api.log 2>&1 &
echo $! >/tmp/infohub-api.pid

cleanup() {
  kill "$(cat /tmp/infohub-api.pid 2>/dev/null)" 2>/dev/null || true
  kill "$(cat /tmp/infohub-agent.pid 2>/dev/null)" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 40); do
  curl -sf http://127.0.0.1:18080/api/v1/healthz >/dev/null && break
  sleep 0.25
done

TOKEN=$(curl -sf -X POST http://127.0.0.1:18080/api/v1/admin/enrollment-tokens \
  -H "Authorization: Bearer smoke-admin" \
  -H "Content-Type: application/json" \
  -d '{"role":"agent"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')

INFOHUB_API_URL=http://127.0.0.1:18080/api/v1 \
INFOHUB_ENROLLMENT_TOKEN="$TOKEN" \
INFOHUB_AGENT_DATA_DIR=/tmp/infohub-smoke/agent \
INFOHUB_MODULES_DIR="$ROOT/modules" \
INFOHUB_INTERVAL_SECONDS=3 \
  "$ROOT/bin/infohub-agent" >/tmp/infohub-agent.log 2>&1 &
echo $! >/tmp/infohub-agent.pid

HOST=""
for _ in $(seq 1 40); do
  HOST=$(curl -sf -H "Authorization: Bearer smoke-admin" http://127.0.0.1:18080/api/v1/hosts \
    | python3 -c 'import sys,json; h=json.load(sys.stdin).get("hosts") or []; print(h[0]["id"] if h else "")' || true)
  [[ -n "$HOST" ]] && break
  sleep 0.5
done
[[ -n "$HOST" ]]

curl -sf -X PUT \
  -H "Authorization: Bearer smoke-admin" \
  -H "Content-Type: application/json" \
  "http://127.0.0.1:18080/api/v1/admin/hosts/${HOST}/modules" \
  -d '{"modules":[{"id":"fixture","enabled":true}]}' >/dev/null

for _ in $(seq 1 40); do
  if curl -sf -H "Authorization: Bearer smoke-admin" http://127.0.0.1:18080/api/v1/dashboard \
    | python3 -c 'import sys,json; d=json.load(sys.stdin); assert len(d["hosts"])>=1; assert "cpu.usage_percent" in (d["hosts"][0].get("latest") or {}); assert any(p.get("module_id")=="fixture" for p in d["pages"]); assert "fixture" in (d["hosts"][0].get("module_data") or {})'; then
    echo SMOKE_OK
    exit 0
  fi
  sleep 0.5
done

echo SMOKE_FAILED
tail -50 /tmp/infohub-api.log || true
tail -50 /tmp/infohub-agent.log || true
exit 1
