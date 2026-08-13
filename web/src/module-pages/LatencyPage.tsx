import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type Target = {
  name?: string
  type?: string
  target?: string
  ok?: boolean
  latency_ms?: number | null
  error?: string
}

type LatencyData = {
  ok_count?: number
  fail_count?: number
  avg_latency_ms?: number | null
  max_latency_ms?: number | null
  targets?: Target[]
}

export default function LatencyPage({ hosts, moduleId = 'latency' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Latency</h1>
        <p className="muted">TCP/HTTP probe times from each reporting host</p>
      </header>
      {views.length === 0 && <div className="card empty">Enable the latency module on a host to see probes.</div>}
      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as LatencyData
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>{view?.quality} · {timeAgo(view?.observed_at || '')}</span>
            </div>
            <div className="stat-row" style={{ marginTop: 12 }}>
              <Stat label="OK" value={`${data.ok_count ?? 0}`} ok={(data.fail_count ?? 0) === 0} />
              <Stat label="Fail" value={`${data.fail_count ?? 0}`} ok={(data.fail_count ?? 0) === 0} />
              <Stat label="Avg" value={data.avg_latency_ms != null ? `${data.avg_latency_ms} ms` : '—'} />
              <Stat label="Max" value={data.max_latency_ms != null ? `${data.max_latency_ms} ms` : '—'} />
            </div>
            <ul className="plain-list" style={{ marginTop: 12 }}>
              {(data.targets || []).map((t) => (
                <li key={`${t.name}-${t.target}`}>
                  <strong>{t.name}</strong>
                  <span className="muted small"> · {t.target}</span>
                  {' — '}
                  {t.ok ? `${t.latency_ms} ms` : t.error || 'failed'}
                </li>
              ))}
            </ul>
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
