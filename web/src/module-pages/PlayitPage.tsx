import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'
import TunnelAddresses from './TunnelAddresses'

type PlayitTunnel = {
  id?: string
  name?: string
  tunnel_type?: string | null
  port_type?: string | null
  enabled?: boolean
  online?: boolean
  offline_reasons?: string[]
  addresses?: string[]
  agent_name?: string | null
  local?: string | null
  region?: string | null
}

type PlayitData = {
  base_url?: string
  fetched_at?: string
  tunnel_count?: number
  online_count?: number
  offline_count?: number
  tunnels?: PlayitTunnel[]
  agent?: {
    agent_id?: string
    account_status?: string
    has_premium?: boolean
    notices?: Array<{ priority?: string; message?: string }>
    pending?: Array<{ name?: string; status?: string; tunnel_type?: string }>
  } | null
}

export default function PlayitPage({ hosts, moduleId = 'playit' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>playit.gg</h1>
        <p className="muted">Public tunnel status from the playit.gg API</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          playit module not reporting yet. Set an agent secret key in <code>config.json</code> / <code>PLAYIT_SECRET_KEY</code>
          or point <code>playit_toml</code> at your local playit.toml, then enable the module.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as PlayitData
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        const tunnels = [...(data.tunnels || [])].sort((a, b) => {
          const ao = a.online ? 0 : 1
          const bo = b.online ? 0 : 1
          if (ao !== bo) return ao - bo
          return String(a.name || '').localeCompare(String(b.name || ''), undefined, { sensitivity: 'base' })
        })
        const agent = data.agent

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">{data.base_url || 'https://api.playit.gg'}</div>

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="Tunnels" value={String(data.tunnel_count ?? 0)} />
              <Stat label="Online" value={String(data.online_count ?? 0)} ok={(data.online_count ?? 0) > 0} />
              <Stat label="Offline" value={String(data.offline_count ?? 0)} ok={(data.offline_count ?? 0) === 0} />
              <Stat
                label="Account"
                value={agent?.account_status || '—'}
                ok={agent?.account_status === 'ready' || agent?.account_status === 'verified'}
              />
            </div>

            {agent && (
              <div className="muted small" style={{ marginTop: 8 }}>
                Agent {agent.agent_id || '—'}
                {agent.has_premium ? ' · premium' : ''}
                {(agent.pending || []).length ? ` · ${agent.pending!.length} pending` : ''}
              </div>
            )}

            {(agent?.notices || []).length > 0 && (
              <div className="card" style={{ marginTop: 12 }}>
                <div className="card-title-row"><strong>Notices</strong></div>
                <ul className="plain-list">
                  {agent!.notices!.map((n, i) => (
                    <li key={i}>
                      <span className="muted small">{n.priority || 'info'}</span> {n.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="card-grid" style={{ marginTop: 16 }}>
              {tunnels.length === 0 && <div className="card empty">No tunnels returned</div>}
              {tunnels.map((t) => (
                <div key={t.id || t.name} className={`card ${t.online ? '' : 'stale'}`} style={{ margin: 0 }}>
                  <div className="card-title-row">
                    <strong>{t.name || 'Tunnel'}</strong>
                    <span className={`badge ${t.online ? 'ok' : 'warn'}`}>{t.online ? 'Online' : 'Offline'}</span>
                  </div>
                  <div className="muted small">
                    {t.tunnel_type || 'custom'} · {t.port_type || 'port'}
                    {t.agent_name ? ` · ${t.agent_name}` : ''}
                    {t.region ? ` · ${t.region}` : ''}
                  </div>
                  <TunnelAddresses addresses={t.addresses} local={t.local} />
                  {(t.offline_reasons || []).length > 0 && (
                    <div className="error" style={{ marginTop: 8 }}>
                      {(t.offline_reasons || []).join(', ')}
                    </div>
                  )}
                </div>
              ))}
            </div>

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
