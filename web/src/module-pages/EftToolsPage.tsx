import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type Probe = {
  ok?: boolean
  status_code?: number | null
  latency_ms?: number | null
  error?: string
  app_title?: boolean
}

type TlsInfo = {
  ok?: boolean
  days_left?: number | null
  expires_at?: string | null
  warning?: boolean
  expired?: boolean
}

type DockerInfo = {
  available?: boolean
  found?: boolean
  running?: boolean
  status?: string | null
  health?: string | null
  started_at?: string | null
  image?: string | null
  name?: string | null
  error?: string
}

export type EftToolsData = {
  source?: string
  fetched_at?: string
  public_host?: string | null
  probe_url?: string
  health?: { status?: string; ok?: boolean }
  http?: Probe
  https?: Probe | null
  tls?: TlsInfo | null
  docker?: DockerInfo
}

export function siteLabel(data: EftToolsData): string {
  if (data.health?.ok && data.http?.ok) return 'Up'
  if (data.http?.ok) return 'Degraded'
  return 'Down'
}

export function tlsLabel(tls?: TlsInfo | null): string {
  if (!tls || tls.days_left == null) return '—'
  if (tls.expired) return 'Expired'
  return `${tls.days_left}d left`
}

export default function EftToolsPage({ hosts, moduleId = 'efttools' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>EFT Tools</h1>
        <p className="muted">Local container and HTTPS health on this host</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          EFT Tools module not reporting yet. Install it on the host that runs the container, set
          <code> public_host </code> in <code>config.json</code>, and enable the module in Settings.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as EftToolsData
        const docker = data.docker || {}
        const http = data.http || {}
        const https = data.https
        const tls = data.tls
        const up = siteLabel(data) === 'Up'
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : view?.quality === 'error' ? 'error' : 'warn'

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">{data.public_host || 'no public host set'}</div>

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="Site" value={siteLabel(data)} ok={up} />
              <Stat
                label="Local HTTP"
                value={http.status_code != null ? String(http.status_code) : '—'}
                ok={!!http.ok}
              />
              <Stat
                label="HTTPS"
                value={https == null ? '—' : https.ok ? 'OK' : 'Down'}
                ok={https == null ? undefined : !!https.ok}
              />
              <Stat label="TLS" value={tlsLabel(tls)} ok={tls ? !tls.warning && !tls.expired : undefined} />
              <Stat
                label="Container"
                value={docker.running ? 'Running' : docker.found ? docker.status || 'Down' : docker.available ? 'Missing' : '—'}
                ok={docker.running}
              />
            </div>

            <div className="summary-strip" style={{ marginTop: 12, padding: 0, border: 'none', background: 'transparent' }}>
              <div>
                <div className="muted small">Local latency</div>
                <div>{http.latency_ms != null ? `${Math.round(http.latency_ms)} ms` : '—'}</div>
              </div>
              <div>
                <div className="muted small">HTTPS latency</div>
                <div>{https?.latency_ms != null ? `${Math.round(https.latency_ms)} ms` : '—'}</div>
              </div>
              <div>
                <div className="muted small">Up since</div>
                <div>{docker.started_at ? timeAgo(docker.started_at) : '—'}</div>
              </div>
              <div>
                <div className="muted small">Image</div>
                <div className="code-inline">{docker.image || docker.name || '—'}</div>
              </div>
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
