import { formatBytes, timeAgo } from './format'

export type BackupInfo = {
  path?: string | null
  found?: boolean
  newest_at?: string | null
  filename?: string | null
  age_hours?: number | null
  size_bytes?: number | null
  stale?: boolean
  max_age_hours?: number
  keep_days?: number
  count?: number
  error?: string | null
  gdrive?: { enabled?: boolean; ok?: boolean; last_success_at?: string | null; unit?: string | null }
}

export type BackupPhrase = {
  text: string
  short: string
  ok: boolean
}

export function backupPhrase(b?: BackupInfo | null): BackupPhrase | null {
  if (!b) return null
  if (!b.found) return { text: 'No backup', short: 'None', ok: false }
  const when = b.newest_at ? timeAgo(b.newest_at) : 'unknown'
  const size = b.size_bytes != null ? ` · ${formatBytes(b.size_bytes)}` : ''
  const drive = b.gdrive?.ok ? ' · Drive' : ''
  return { text: `Backup ${when}${size}${drive}`, short: when, ok: !b.stale }
}
