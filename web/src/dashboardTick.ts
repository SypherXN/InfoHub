import type { Dashboard } from './api'

function metricKey(value: unknown): string {
  if (!value || typeof value !== 'object') return ''
  const v = value as { value?: unknown; observed_at?: unknown }
  return `${String(v.value ?? '')}:${String(v.observed_at ?? '')}`
}

/** Stable snapshot of dashboard content, ignoring generated_at. */
export function dashboardTickKey(dash: Dashboard): string {
  const parts: string[] = []
  const backup = dash.backup
  if (backup) {
    parts.push(backup.filename || '', backup.newest_at || '', String(backup.stale), backup.error || '')
  }
  for (const host of dash.hosts) {
    parts.push(host.id, host.hostname, host.last_seen_at || '', host.stale ? '1' : '0')
    const latest = host.latest || {}
    for (const name of Object.keys(latest).sort()) {
      if (name.startsWith('_')) continue
      parts.push(name, metricKey(latest[name]))
    }
    const md = host.module_data || {}
    for (const id of Object.keys(md).sort()) {
      const view = md[id]
      parts.push(id, view.observed_at, view.quality, view.error || '', view.stale ? '1' : '0')
    }
  }
  return parts.join('|')
}
