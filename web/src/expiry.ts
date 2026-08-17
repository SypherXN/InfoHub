import type { HostSummary } from './api'
import { hostState } from './format'
import { extractTailscale, keyExpiryInfo } from './tailscale'

export type ExpiryItem = {
  id: string
  name: string
  kind: 'tls' | 'token'
  days_left: number | null
  expires_at?: string
  expired?: boolean
  warning?: boolean
  detail?: string
}

const TLS_ERROR_DAYS = 7
const TLS_WARN_DAYS = 21

function rusttoolsData(host: HostSummary): Record<string, unknown> | null {
  const on = (host.modules || []).some((m) => m.id === 'rusttools' && m.enabled)
  if (!on) return null
  const view = host.module_data?.rusttools
  const data = view?.data
  return data && typeof data === 'object' ? (data as Record<string, unknown>) : null
}

export function hostExpiry(host: HostSummary): ExpiryItem[] {
  const items: ExpiryItem[] = []
  const state = hostState(host.latest)
  const certs = state?.certs
  if (certs && typeof certs === 'object') {
    const list = Array.isArray((certs as { items?: unknown }).items)
      ? ((certs as { items: Array<Record<string, unknown>> }).items)
      : []
    for (const raw of list) {
      const name = typeof raw.name === 'string' && raw.name.trim() ? raw.name.trim() : 'certificate'
      const port = typeof raw.port === 'number' ? raw.port : null
      const days = typeof raw.days_left === 'number' ? raw.days_left : null
      const expired = !!raw.expired || (days != null && days <= 0 && !!raw.warning)
      items.push({
        id: `tls:${port ?? name}`,
        name,
        kind: 'tls',
        days_left: days,
        expires_at: typeof raw.not_after === 'string' ? raw.not_after : undefined,
        expired,
        warning: !!raw.warning || expired || (days != null && days <= TLS_WARN_DAYS),
        detail: port != null ? `:${port}` : undefined,
      })
    }
  }

  const data = rusttoolsData(host)
  const health = data?.health && typeof data.health === 'object' ? (data.health as Record<string, unknown>) : null
  const fcm = health?.fcm && typeof health.fcm === 'object' ? (health.fcm as Record<string, unknown>) : null
  if (fcm?.configured) {
    const days = typeof fcm.days_remaining === 'number' ? fcm.days_remaining : null
    const label = typeof fcm.label === 'string' && fcm.label.trim() ? fcm.label.trim() : 'Rust+ FCM'
    items.push({
      id: 'token:fcm',
      name: label,
      kind: 'token',
      days_left: days,
      expires_at: typeof fcm.expires_at === 'string' ? fcm.expires_at : undefined,
      expired: !!fcm.expired,
      warning: !!fcm.warning || !!fcm.expired,
    })
  }

  const ts = extractTailscale(host)
  if (ts?.key_expiry) {
    const info = keyExpiryInfo(ts.key_expiry)
    if (info) {
      const t = new Date(ts.key_expiry).getTime()
      const days = Number.isNaN(t) ? null : Math.max(0, Math.floor((t - Date.now()) / 86400_000))
      const expired = info.label === 'expired'
      items.push({
        id: 'token:tailscale',
        name: 'Tailscale key',
        kind: 'token',
        days_left: expired ? 0 : days,
        expires_at: ts.key_expiry,
        expired,
        warning: info.warn || expired,
      })
    }
  }
  return items
}

export function expiryVisible(items: ExpiryItem[]): boolean {
  return items.length > 0
}

export function expiryBadge(items: ExpiryItem[]): { label: string; tone: 'ok' | 'warn' | 'error' } | null {
  if (items.length === 0) return null
  if (items.some((i) => i.expired || (i.days_left != null && i.days_left <= TLS_ERROR_DAYS))) {
    return { label: 'Expiring', tone: 'error' }
  }
  if (items.some((i) => i.warning)) return { label: 'Soon', tone: 'warn' }
  return { label: 'OK', tone: 'ok' }
}

export function expiryLine(item: ExpiryItem): string {
  if (item.expired) return 'expired'
  if (item.days_left == null) return item.detail || ''
  if (item.days_left === 1) return '1 day left'
  return `${item.days_left}d left`
}

export { TLS_ERROR_DAYS, TLS_WARN_DAYS }
