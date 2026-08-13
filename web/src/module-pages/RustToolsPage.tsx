import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type RustToolsData = {
  source?: string
  database_path?: string
  fetched_at?: string
  enrichment?: string
  health?: {
    status?: string
    database?: string
    rustplus?: { connected?: boolean | null; activeServerId?: string | null }
    fcm?: { configured?: boolean; label?: string | null; listening?: boolean | null }
  }
  server?: {
    id?: string
    name?: string
    endpoint?: string
    map_parse_status?: string | null
    map_size?: number | null
    tracked_wipe_at?: string | null
  } | null
  inventory?: {
    user_count?: number
    entity_count?: number
    automation_enabled_count?: number
  }
  recent_team_events?: Array<{ name?: string; event?: string; at?: string | null }>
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
              <Stat label="FCM" value={fcm.configured ? 'Configured' : 'Missing'} ok={!!fcm.configured} />
              <Stat label="Entities" value={String(inv?.entity_count ?? '—')} />
              <Stat label="Automations" value={String(inv?.automation_enabled_count ?? '—')} />
            </div>

            <div className="summary-strip" style={{ marginTop: 12, padding: 0, border: 'none', background: 'transparent' }}>
              <div>
                <div className="muted small">Active server</div>
                <div>{data.server?.name || '—'}</div>
                <div className="code-inline">{data.server?.endpoint || data.server?.id || '—'}</div>
              </div>
              <div>
                <div className="muted small">Map</div>
                <div>{data.server?.map_parse_status || '—'}</div>
                <div className="muted small">{data.server?.map_size ? `${data.server.map_size}m` : ''}</div>
              </div>
              <div>
                <div className="muted small">Users</div>
                <div className="big">{inv?.user_count ?? '—'}</div>
              </div>
              <div>
                <div className="muted small">FCM label</div>
                <div>{fcm.label || '—'}</div>
              </div>
            </div>

            {(data.recent_team_events || []).length > 0 && (
              <div className="card" style={{ marginTop: 16 }}>
                <div className="card-title-row"><strong>Recent team events</strong></div>
                <ul className="plain-list">
                  {(data.recent_team_events || []).map((e, i) => (
                    <li key={`${e.name}-${i}`}>
                      {e.name || 'Unknown'} · {e.event || 'event'}
                      {e.at ? <span className="muted small"> · {timeAgo(e.at)}</span> : null}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

function Stat({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${ok === false ? 'error' : ''}`}>{value}</div>
    </div>
  )
}
