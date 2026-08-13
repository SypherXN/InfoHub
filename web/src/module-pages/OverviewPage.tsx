import type { ModulePageProps } from './registry'
import { metricNumber, formatBytes, formatUptime, timeAgo, hostState } from '../format'

export default function OverviewPage({ hosts, onSelectHost }: ModulePageProps) {
  return (
    <div className="page">
      <header className="page-header">
        <h1>Overview</h1>
        <p className="muted">Tap a host for details</p>
      </header>
      <div className="card-grid">
        {hosts.length === 0 && <div className="card empty">No hosts enrolled yet</div>}
        {hosts.map((h) => {
          const cpu = metricNumber(h.latest, 'cpu.usage_percent')
          const mem = metricNumber(h.latest, 'mem.used_percent')
          const disk = metricNumber(h.latest, 'disk.used_percent')
          const temp = metricNumber(h.latest, 'temp.cpu_celsius') ?? metricNumber(h.latest, 'temp.max_celsius')
          const state = hostState(h.latest)
          const network = (state?.network && typeof state.network === 'object' ? state.network : {}) as {
            local_ipv4?: string
            public_ip?: string
            tailscale?: { ipv4?: string; online?: boolean; available?: boolean }
          }
          const localIP = network.local_ipv4 || (state?.local_ip as string | undefined)
          const tsIP = network.tailscale?.ipv4 || (state?.tailscale_ip as string | undefined)
          const tsOk = !!network.tailscale?.online
          return (
            <button key={h.id} className={`card host-card ${h.stale ? 'stale' : ''}`} onClick={() => onSelectHost(h.id)}>
              <div className="card-title-row">
                <strong>{h.hostname}</strong>
                <span className={`badge ${h.stale ? 'warn' : 'ok'}`}>{h.stale ? 'Stale' : 'Live'}</span>
              </div>
              <div className="muted small">{h.os}/{h.arch} · {timeAgo(h.last_seen_at)}</div>
              <div className="stat-row">
                <Stat label="CPU" value={cpu != null ? `${cpu.toFixed(0)}%` : '—'} />
                <Stat label="RAM" value={mem != null ? `${mem.toFixed(0)}%` : '—'} />
                <Stat label="Disk" value={disk != null ? `${disk.toFixed(0)}%` : '—'} />
                <Stat label="Temp" value={temp != null ? `${temp.toFixed(0)}°C` : '—'} />
              </div>
              <div className="muted small" style={{ marginTop: 10 }}>
                {localIP || '—'}
                {tsIP ? ` · ts ${tsIP}${tsOk ? '' : ' (down)'}` : ''}
                {network.public_ip ? ` · pub ${network.public_ip}` : ''}
              </div>
            </button>
          )
        })}
      </div>
      {hosts[0] && (
        <div className="card summary-strip">
          <div>
            <div className="muted small">Sample host memory</div>
            <div className="big">{formatBytes(metricNumber(hosts[0].latest, 'mem.used_bytes'))} / {formatBytes(metricNumber(hosts[0].latest, 'mem.total_bytes'))}</div>
          </div>
          <div>
            <div className="muted small">Uptime</div>
            <div className="big">{formatUptime(metricNumber(hosts[0].latest, 'host.uptime_seconds'))}</div>
          </div>
        </div>
      )}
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
