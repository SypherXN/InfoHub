import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

export default function FixturePage({ hosts, moduleId = 'fixture' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, data: h.module_data?.[moduleId] }))
    .filter((x) => x.data)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Fixture Module</h1>
        <p className="muted">Purpose-built page for the fixture module data contract.</p>
      </header>
      {views.length === 0 && <div className="card empty">Fixture module not reporting yet. Enable it on a host.</div>}
      {views.map(({ host, data }) => (
        <div key={host.id} className={`card ${data?.stale ? 'stale' : ''}`}>
          <div className="card-title-row">
            <strong>{host.hostname}</strong>
            <span className={`badge ${data?.quality === 'ok' && !data.stale ? 'ok' : 'warn'}`}>
              {data?.quality || 'unknown'} · {timeAgo(data?.observed_at || '')}
            </span>
          </div>
          <p>{String(data?.data?.message ?? 'No message')}</p>
          <pre className="code-block">{JSON.stringify(data?.data ?? {}, null, 2)}</pre>
          {data?.error && <p className="error">{data.error}</p>}
        </div>
      ))}
    </div>
  )
}
