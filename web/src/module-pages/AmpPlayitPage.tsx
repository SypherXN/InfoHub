import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type AmpInstance = {
  id?: string
  name?: string
  friendly_name?: string
  module?: string
  running?: boolean
  state?: string
  players?: number | null
  players_max?: number | null
}

type PlayitTunnel = {
  id?: string
  name?: string
  online?: boolean
  addresses?: string[]
  local?: string | null
  tunnel_type?: string | null
  offline_reasons?: string[]
}

function norm(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, '')
}

function scoreMatch(instance: AmpInstance, tunnel: PlayitTunnel): number {
  const names = [instance.friendly_name, instance.name, instance.module, instance.id]
    .filter(Boolean)
    .map((x) => norm(String(x)))
  const tName = norm(tunnel.name || '')
  let score = 0
  for (const n of names) {
    if (!n || !tName) continue
    if (n === tName) score = Math.max(score, 100)
    else if (n.includes(tName) || tName.includes(n)) score = Math.max(score, 70)
  }
  const local = String(tunnel.local || '')
  const portMatch = local.match(/:(\d+)\s*$/)
  if (portMatch && (instance.name || '').includes(portMatch[1])) score = Math.max(score, 60)
  return score
}

/** Correlates AMP instances with playit.gg tunnels across hosts (UI-only, no collector). */
export default function AmpPlayitPage({ hosts }: ModulePageProps) {
  const ampViews = hosts.flatMap((h) => {
    const view = h.module_data?.amp
    if (!view) return []
    const data = (view.data || {}) as { instances?: AmpInstance[]; fetched_at?: string }
    return [{ host: h, view, instances: data.instances || [] }]
  })
  const playitViews = hosts.flatMap((h) => {
    const view = h.module_data?.playit
    if (!view) return []
    const data = (view.data || {}) as { tunnels?: PlayitTunnel[] }
    return [{ host: h, view, tunnels: data.tunnels || [] }]
  })

  const allTunnels = playitViews.flatMap((p) => p.tunnels.map((t) => ({ ...t, hostName: p.host.hostname })))
  const usedTunnelIds = new Set<string>()

  const rows = ampViews.flatMap(({ host, view, instances }) =>
    instances.map((inst) => {
      let best: { tunnel: PlayitTunnel & { hostName?: string }; score: number } | null = null
      for (const t of allTunnels) {
        const s = scoreMatch(inst, t)
        if (s >= 50 && (!best || s > best.score)) best = { tunnel: t, score: s }
      }
      if (best?.tunnel.id) usedTunnelIds.add(best.tunnel.id)
      return { host, ampView: view, inst, match: best }
    }),
  )

  const unmatchedTunnels = allTunnels.filter((t) => t.id && !usedTunnelIds.has(t.id))

  return (
    <div className="page">
      <header className="page-header">
        <h1>Game Access</h1>
        <p className="muted">AMP instances correlated with playit.gg tunnels</p>
      </header>

      {ampViews.length === 0 && playitViews.length === 0 && (
        <div className="card empty">Enable AMP and/or playit modules to see correlated game access status.</div>
      )}

      <div className="stat-row">
        <Stat label="AMP instances" value={String(rows.length)} />
        <Stat label="Matched tunnels" value={String(rows.filter((r) => r.match).length)} />
        <Stat label="Unmatched tunnels" value={String(unmatchedTunnels.length)} />
        <Stat
          label="Playable"
          value={String(rows.filter((r) => r.inst.running && r.match?.tunnel.online).length)}
          ok
        />
      </div>

      <div className="card-grid" style={{ marginTop: 16 }}>
        {rows.map(({ host, ampView, inst, match }) => {
          const title = inst.friendly_name || inst.name || inst.id || 'Instance'
          const playable = !!inst.running && !!match?.tunnel.online
          const warn = !playable
          return (
            <div key={`${host.id}-${inst.id || title}`} className={`card ${warn ? 'stale' : ''}`} style={{ margin: 0 }}>
              <div className="card-title-row">
                <strong>{title}</strong>
                <span className={`badge ${playable ? 'ok' : 'warn'}`}>
                  {playable ? 'Reachable' : inst.running ? 'No tunnel' : 'Stopped'}
                </span>
              </div>
              <div className="muted small">
                AMP on {host.hostname} · {inst.state || 'unknown'}
                {typeof inst.players === 'number' ? ` · ${inst.players}${inst.players_max != null ? `/${inst.players_max}` : ''} players` : ''}
                {' · '}
                {timeAgo(ampView.observed_at)}
              </div>
              {match ? (
                <div style={{ marginTop: 10 }}>
                  <div>
                    Tunnel <strong>{match.tunnel.name}</strong>
                    <span className={`badge ${match.tunnel.online ? 'ok' : 'warn'}`} style={{ marginLeft: 8 }}>
                      {match.tunnel.online ? 'Online' : 'Offline'}
                    </span>
                  </div>
                  <div className="code-inline" style={{ display: 'block', marginTop: 8, userSelect: 'text' }}>
                    {(match.tunnel.addresses || []).join('\n') || match.tunnel.local || '—'}
                  </div>
                </div>
              ) : (
                <div className="muted small" style={{ marginTop: 10 }}>No matching playit tunnel</div>
              )}
            </div>
          )
        })}
      </div>

      {unmatchedTunnels.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="card-title-row"><strong>Unmatched playit tunnels</strong></div>
          <ul className="plain-list">
            {unmatchedTunnels.map((t) => (
              <li key={t.id || t.name}>
                {t.name} · {t.online ? 'online' : 'offline'}
                {(t.addresses || [])[0] ? ` · ${(t.addresses || [])[0]}` : ''}
              </li>
            ))}
          </ul>
        </div>
      )}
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
