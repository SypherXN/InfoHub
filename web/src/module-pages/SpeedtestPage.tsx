import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type SpeedData = {
  mode?: string
  result?: {
    provider?: string
    download_mbps?: number | null
    upload_mbps?: number | null
    ping_ms?: number | null
    server?: string | null
  } | null
}

export default function SpeedtestPage({ hosts, moduleId = 'speedtest' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Speedtest</h1>
        <p className="muted">Periodic internet throughput sample</p>
      </header>
      {views.length === 0 && <div className="card empty">Enable the speedtest module (default hourly) on a host.</div>}
      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as SpeedData
        const r = data.result
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>{view?.quality} · {timeAgo(view?.observed_at || '')}</span>
            </div>
            <div className="muted small">{r?.provider || data.mode || 'speedtest'}{r?.server ? ` · ${r.server}` : ''}</div>
            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="Down" value={r?.download_mbps != null ? `${r.download_mbps} Mbps` : '—'} />
              <Stat label="Up" value={r?.upload_mbps != null ? `${r.upload_mbps} Mbps` : '—'} />
              <Stat label="Ping" value={r?.ping_ms != null ? `${Number(r.ping_ms).toFixed(0)} ms` : '—'} />
            </div>
            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className="stat-value">{value}</div>
    </div>
  )
}
