import type { HostSummary } from './api'
import { hostState, timeAgo } from './format'

export type IPChange = {
  previous?: string
  current?: string
  changed_at?: string
}

export type HostIPChanges = {
  local?: IPChange | null
  public?: IPChange | null
}

const ATTENTION_MS = 24 * 3600_000

export function hostIPChanges(host: HostSummary): HostIPChanges {
  const state = hostState(host.latest)
  const network = state?.network && typeof state.network === 'object' ? (state.network as Record<string, unknown>) : null
  const raw = network?.ip_changes && typeof network.ip_changes === 'object' ? (network.ip_changes as Record<string, unknown>) : null
  return {
    local: asChange(raw?.local_ipv4),
    public: asChange(raw?.public_ip),
  }
}

function asChange(value: unknown): IPChange | null {
  if (!value || typeof value !== 'object') return null
  const row = value as IPChange
  if (!row.previous && !row.current && !row.changed_at) return null
  return row
}

export function ipChangeIsRecent(change?: IPChange | null, now = Date.now()): boolean {
  if (!change?.changed_at) return false
  const t = Date.parse(change.changed_at)
  if (Number.isNaN(t)) return false
  return now - t < ATTENTION_MS
}

export function ipChangeLine(kind: 'Local' | 'Public', change?: IPChange | null): string | null {
  if (!change?.previous || !change.changed_at) return null
  return `${kind} was ${change.previous} · ${timeAgo(change.changed_at)}`
}
