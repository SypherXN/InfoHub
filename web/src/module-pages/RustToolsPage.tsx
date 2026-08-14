import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

export type RustToolsFcm = {
  configured?: boolean
  label?: string | null
  listening?: boolean | null
  registered_at?: string | null
  expires_at?: string | null
  days_remaining?: number | null
  warning?: boolean
  expired?: boolean
  is_active?: boolean
  server_count?: number
  active_server_name?: string | null
}

export type RustToolsAlarm = {
  id?: string
  name?: string
  last_triggered_at?: string | null
}

export type RustToolsTeamEvent = {
  kind?: string
  name?: string
  event?: string
  at?: string | null
  grid?: string | null
}

export type RustToolsWorldEvent = {
  label?: string
  at?: string | null
}

type RustToolsData = {
  source?: string
  database_path?: string
  fetched_at?: string
  enrichment?: string
  health?: {
    status?: string
    database?: string
    rustplus?: { connected?: boolean | null; activeServerId?: string | null }
    fcm?: RustToolsFcm
  }
  server?: {
    id?: string
    name?: string
    endpoint?: string
    map_parse_status?: string | null
    map_size?: number | null
    tracked_wipe_at?: string | null
  } | null
  servers?: Array<{
    id?: string
    name?: string
    endpoint?: string
    is_active?: boolean
    map_size?: number | null
    tracked_wipe_at?: string | null
  }>
  fcm_credentials?: RustToolsFcm[]
  inventory?: {
    user_count?: number
    entity_count?: number
    automation_enabled_count?: number
    alarms_paired?: number
    switches_paired?: number
    storage_monitors?: number
  }
  recent_alarms?: RustToolsAlarm[]
  recent_team_events?: RustToolsTeamEvent[]
  world_events?: RustToolsWorldEvent[] | Record<string, unknown> | null
}

const RECENT_ALARM_MS = 30 * 60 * 1000

export function isRecentAlarm(at?: string | null, now = Date.now()): boolean {
  if (!at) return false
  const ms = Date.parse(at)
  return Number.isFinite(ms) && now - ms <= RECENT_ALARM_MS
}

export function teamEventLabel(event: RustToolsTeamEvent): string {
  const kind = (event.kind || '').toLowerCase()
  if (kind === 'joined' || event.event === 'connected') return 'joined'
  if (kind === 'left' || event.event === 'disconnected') return 'left'
  if (kind === 'died' || event.event === 'death') return 'died'
  return event.kind || event.event || 'event'
}

export function worldEventList(raw: RustToolsData['world_events']): RustToolsWorldEvent[] {
  return Array.isArray(raw) ? raw : []
}

export function shortName(name?: string | null, max = 36): string {
  const value = (name || '').trim()
  if (!value) return '—'
  if (value.length <= max) return value
  return `${value.slice(0, max - 1)}…`
}

export default function RustToolsPage({ hosts, moduleId = 'rusttools' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>RustTools</h1>
        <p className="muted">Local SQLite snapshot from the RustTools host</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          RustTools module not reporting yet. Install it on the RustTools host, point
          <code> database_path </code> / <code>RUSTTOOLS_DATABASE_PATH</code> at
          <code> rusttools.db</code>, and enable the module in Settings.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as RustToolsData
        const health = data.health
        const fcm = health?.fcm || {}
        const inv = data.inventory
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        const credentials = data.fcm_credentials?.length ? data.fcm_credentials : fcm.configured ? [fcm] : []
        const world = worldEventList(data.world_events)
        const extraServers = (data.servers || []).filter((s) => s.id && s.id !== data.server?.id)

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">
              {data.source || 'sqlite'} · {data.database_path || 'unknown db'}
            </div>

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="DB" value={health?.status || '—'} ok={health?.status === 'ok'} />
              <Stat
                label="FCM"
                value={fcmStatusLabel(fcm)}
                ok={!!fcm.configured && !fcm.expired && !fcm.warning}
              />
              <Stat label="Alarms" value={String(inv?.alarms_paired ?? '—')} />
              <Stat label="Switches" value={String(inv?.switches_paired ?? '—')} />
              <Stat label="Users" value={String(inv?.user_count ?? '—')} />
            </div>

            <div className="summary-strip" style={{ marginTop: 12, padding: 0, border: 'none', background: 'transparent' }}>
              <div>
                <div className="muted small">Active server</div>
                <div>{shortName(data.server?.name, 42)}</div>
                <div className="code-inline">{data.server?.endpoint || data.server?.id || '—'}</div>
              </div>
              <div>
                <div className="muted small">Map / wipe</div>
                <div>{data.server?.map_size ? `${data.server.map_size}m` : data.server?.map_parse_status || '—'}</div>
                <div className="muted small">{data.server?.tracked_wipe_at ? timeAgo(data.server.tracked_wipe_at) : ''}</div>
              </div>
              <div>
                <div className="muted small">FCM expiry</div>
                <div>{fcm.days_remaining != null ? `${fcm.days_remaining}d left` : '—'}</div>
                <div className="muted small">{fcm.expires_at ? new Date(fcm.expires_at).toLocaleDateString() : ''}</div>
              </div>
              <div>
                <div className="muted small">Devices</div>
                <div className="big">{inv?.entity_count ?? '—'}</div>
              </div>
            </div>

            {extraServers.length > 0 && (
              <p className="muted small" style={{ marginTop: 8 }}>
                Also paired: {extraServers.map((s) => `${shortName(s.name, 28)}${s.is_active ? ' (active)' : ''}`).join(', ')}
              </p>
            )}

            {credentials.length > 0 && (
              <section style={{ marginTop: 16 }}>
                <div className="card-title-row">
                  <strong>FCM credentials</strong>
                  <span className="muted small">~90 day refresh window</span>
                </div>
                <div className="rt-fcm-grid">
                  {credentials.map((cred, i) => (
                    <FcmCard key={cred.label || String(i)} cred={cred} />
                  ))}
                </div>
              </section>
            )}

            <div className="chart-grid" style={{ marginTop: 16 }}>
              <FeedCard
                title="Smart alarms"
                empty={inv?.alarms_paired ? 'Paired, no triggers stored yet' : 'No smart alarms paired'}
                items={(data.recent_alarms || []).map((alarm) => ({
                  title: alarm.name || 'Alarm',
                  detail: alarm.last_triggered_at ? timeAgo(alarm.last_triggered_at) : 'never',
                  recent: isRecentAlarm(alarm.last_triggered_at),
                }))}
              />
              <FeedCard
                title="Team events"
                empty="No recent joins, leaves, or deaths"
                items={(data.recent_team_events || []).map((event) => ({
                  title: `${event.name || 'Unknown'} ${teamEventLabel(event)}`,
                  detail: [event.grid, event.at ? timeAgo(event.at) : ''].filter(Boolean).join(' · '),
                  recent: teamEventLabel(event) === 'died',
                }))}
              />
              <FeedCard
                title="World events"
                empty="No persisted cargo / heli / oil times yet"
                items={world.map((event) => ({
                  title: event.label || 'Event',
                  detail: event.at ? timeAgo(event.at) : '',
                }))}
              />
            </div>

            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

function FcmCard({ cred }: { cred: RustToolsFcm }) {
  const tone = cred.expired ? 'error' : cred.warning ? 'warn' : cred.is_active === false ? '' : 'ok'
  return (
    <div className={`card rt-fcm-card ${cred.expired ? 'stale' : ''}`} style={{ margin: 0 }}>
      <div className="card-title-row">
        <strong>{cred.label || 'FCM'}</strong>
        <span className={`badge ${tone || ''}`}>{fcmBadge(cred)}</span>
      </div>
      <div className="mta-lane-metrics" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div>
          <div className="muted small">Registered</div>
          <div>{cred.registered_at ? timeAgo(cred.registered_at) : '—'}</div>
        </div>
        <div>
          <div className="muted small">Expires</div>
          <div className={cred.expired ? 'error' : cred.warning ? 'stat-value down' : ''}>
            {cred.days_remaining != null ? `${cred.days_remaining}d` : '—'}
          </div>
          <div className="muted small">{cred.expires_at ? new Date(cred.expires_at).toLocaleDateString() : ''}</div>
        </div>
      </div>
      {cred.active_server_name ? (
        <div className="muted small" style={{ marginTop: 8 }}>{shortName(cred.active_server_name, 40)}</div>
      ) : null}
    </div>
  )
}

function FeedCard({
  title,
  empty,
  items,
}: {
  title: string
  empty: string
  items: Array<{ title: string; detail?: string; recent?: boolean }>
}) {
  return (
    <div className="card" style={{ margin: 0 }}>
      <div className="card-title-row"><strong>{title}</strong></div>
      {items.length === 0 ? (
        <p className="muted" style={{ margin: '8px 0 0' }}>{empty}</p>
      ) : (
        <ul className="plain-list rt-feed">
          {items.map((item, i) => (
            <li key={`${item.title}-${i}`} className={item.recent ? 'rt-recent' : ''}>
              <strong>{item.title}</strong>
              {item.detail ? <span className="muted small"> · {item.detail}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function fcmStatusLabel(fcm: RustToolsFcm): string {
  if (!fcm.configured) return 'Missing'
  if (fcm.expired) return 'Expired'
  if (fcm.warning) return fcm.days_remaining != null ? `${fcm.days_remaining}d left` : 'Expiring'
  return 'OK'
}

function fcmBadge(cred: RustToolsFcm): string {
  if (cred.expired) return 'Expired'
  if (cred.warning) return 'Expiring'
  if (cred.is_active === false) return 'Standby'
  return 'Active'
}

function Stat({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${ok === false ? 'error' : ''}`}>{value}</div>
    </div>
  )
}
