import type { HostSummary } from './api'

export function metricNumber(latest: HostSummary['latest'], name: string): number | null {
  const raw = latest?.[name]
  if (!raw || typeof raw !== 'object') return null
  const value = (raw as { value?: unknown }).value
  return typeof value === 'number' ? value : null
}

export function formatBytes(n: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = n
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}

export function formatUptime(seconds: number | null): string {
  if (seconds == null) return '—'
  const s = Math.floor(seconds)
  const d = Math.floor(s / 86400)
  const h = Math.floor((s % 86400) / 3600)
  const m = Math.floor((s % 3600) / 60)
  if (d > 0) return `${d}d ${h}h`
  if (h > 0) return `${h}h ${m}m`
  return `${m}m`
}

export function timeAgo(iso: string): string {
  if (!iso) return 'never'
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return 'unknown'
  const sec = Math.max(0, Math.floor((Date.now() - t) / 1000))
  if (sec < 60) return `${sec}s ago`
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`
  return `${Math.floor(sec / 86400)}d ago`
}

export function hostState(latest: HostSummary['latest']): Record<string, unknown> | null {
  const raw = latest?.['_state']
  if (!raw || typeof raw !== 'object') return null
  return raw as Record<string, unknown>
}
