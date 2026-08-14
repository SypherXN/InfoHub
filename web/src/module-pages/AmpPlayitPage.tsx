import { useEffect, useMemo, useState } from 'react'
import type { ModulePageProps } from './registry'
import { gameInstances, sortActiveFirst, compareActiveFirst } from '../ampInstances'
import { isAmpPlayitMatch, scoreAmpPlayitMatch } from '../ampPlayit'
import { timeAgo } from '../format'
import TunnelAddresses from './TunnelAddresses'
import { AmpInstanceDetail, type AmpInstance } from './AmpPage'

type PlayitTunnel = {
  id?: string
  name?: string
  online?: boolean
  addresses?: string[]
  local?: string | null
  tunnel_type?: string | null
  offline_reasons?: string[]
}

function instanceKey(hostId: string, inst: AmpInstance): string {
  return `${hostId}:${inst.id || inst.name || inst.friendly_name || 'instance'}`
}

/** Correlates AMP instances with playit.gg tunnels across hosts (UI-only, no collector). */
export default function AmpPlayitPage({ hosts }: ModulePageProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null)

  const ampViews = hosts.flatMap((h) => {
    const view = h.module_data?.amp
    if (!view) return []
    const data = (view.data || {}) as { instances?: AmpInstance[]; fetched_at?: string }
    return [{ host: h, view, instances: sortActiveFirst(gameInstances(data.instances)) }]
  })
  const playitViews = hosts.flatMap((h) => {
    const view = h.module_data?.playit
    if (!view) return []
    const data = (view.data || {}) as { tunnels?: PlayitTunnel[] }
    return [{ host: h, view, tunnels: data.tunnels || [] }]
  })

  const allTunnels = playitViews.flatMap((p) => p.tunnels.map((t) => ({ ...t, hostName: p.host.hostname })))
  const usedTunnelIds = new Set<string>()

  const rows = ampViews
    .flatMap(({ host, view, instances }) =>
      instances.map((inst) => {
        let best: { tunnel: PlayitTunnel & { hostName?: string }; score: number } | null = null
        for (const t of allTunnels) {
          const s = scoreAmpPlayitMatch(inst, t)
          if (!isAmpPlayitMatch(s)) continue
          if (
            !best ||
            s > best.score ||
            (s === best.score && t.online && !best.tunnel.online)
          ) {
            best = { tunnel: t, score: s }
          }
        }
        if (best?.tunnel.id) usedTunnelIds.add(best.tunnel.id)
        return { host, ampView: view, inst, match: best }
      }),
    )
    .sort((a, b) => compareActiveFirst(a.inst, b.inst))

  const unmatchedTunnels = allTunnels
    .filter((t) => t.id && !usedTunnelIds.has(t.id))
    .sort((a, b) => {
      const ao = a.online ? 0 : 1
      const bo = b.online ? 0 : 1
      if (ao !== bo) return ao - bo
      return String(a.name || '').localeCompare(String(b.name || ''), undefined, { sensitivity: 'base' })
    })

  const selected = useMemo(() => {
    if (!selectedKey) return null
    return rows.find((r) => instanceKey(r.host.id, r.inst) === selectedKey) || null
  }, [selectedKey, rows])

  useEffect(() => {
    if (selectedKey && !selected) setSelectedKey(null)
  }, [selectedKey, selected])

  if (selected) {
    return (
      <AmpInstanceDetail
        hostname={selected.host.hostname}
        observedAt={selected.ampView?.observed_at || ''}
        stale={!!selected.ampView?.stale}
        inst={selected.inst}
        onBack={() => setSelectedKey(null)}
        backLabel="← Game Access"
        backAriaLabel="Back to game access"
      />
    )
  }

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
            <button
              key={`${host.id}-${inst.id || title}`}
              type="button"
              className={`card ${warn ? 'stale' : ''}`}
              style={{ margin: 0 }}
              aria-label={`Open ${title}`}
              onClick={() => setSelectedKey(instanceKey(host.id, inst))}
            >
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
                  <TunnelAddresses addresses={match.tunnel.addresses} local={match.tunnel.local} />
                </div>
              ) : (
                <div className="muted small" style={{ marginTop: 10 }}>No matching playit tunnel</div>
              )}
            </button>
          )
        })}
      </div>

      {unmatchedTunnels.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="card-title-row"><strong>Unmatched playit tunnels</strong></div>
          <div className="card-grid" style={{ marginTop: 12 }}>
            {unmatchedTunnels.map((t) => (
              <div key={t.id || t.name} className={`card ${t.online ? '' : 'stale'}`} style={{ margin: 0 }}>
                <div className="card-title-row">
                  <strong>{t.name}</strong>
                  <span className={`badge ${t.online ? 'ok' : 'warn'}`}>{t.online ? 'Online' : 'Offline'}</span>
                </div>
                <TunnelAddresses addresses={t.addresses} local={t.local} />
              </div>
            ))}
          </div>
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
