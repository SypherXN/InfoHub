import type { ModulePageProps } from './registry'
import {
  formatLatency,
  keyExpiryInfo,
  mergeTailnetNodes,
  shortTailscaleVersion,
  tailscalePathLabel,
} from '../tailscale'
import { formatBytes, timeAgo } from '../format'

export default function TailscalePage({ hosts }: ModulePageProps) {
  const { tailnet, nodes, online } = mergeTailnetNodes(hosts)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Tailscale</h1>
        <p className="muted">{tailnet || 'Tailnet'} · {online} online · {nodes.length} devices</p>
      </header>

      {nodes.length === 0 && (
        <div className="card empty">No Tailscale clients reported yet. Enroll an agent with Tailscale installed.</div>
      )}

      <div className="card-grid">
        {nodes.map((n) => {
          const path = tailscalePathLabel(n)
          const expiry = keyExpiryInfo(n.key_expiry)
          const version = shortTailscaleVersion(n.version)
          return (
            <div key={n.key} className={`card ts-card ${n.online ? '' : 'stale'}`}>
              <div className="card-title-row">
                <strong>{n.hostname}</strong>
                <span className={`badge ${n.online ? 'ok' : 'warn'}`}>
                  {n.online ? (n.active ? 'Active' : 'Online') : 'Offline'}
                </span>
              </div>
              <div className="ts-stats">
                <Stat label="IP" value={n.ipv4 || '—'} />
                <Stat label="OS" value={n.os || '—'} />
                <Stat label="Rx" value={formatBytes(n.rx_bytes ?? null)} />
                <Stat label="Tx" value={formatBytes(n.tx_bytes ?? null)} />
                <Stat label="Latency" value={formatLatency(n.latency_ms)} />
                <Stat label="Version" value={version || '—'} />
                <Stat label="Key expiry" value={expiry?.label || '—'} warn={expiry?.warn} />
                <Stat label="Path" value={path || '—'} />
              </div>
              <div className="muted small ts-card-meta">
                {[
                  n.dns_name,
                  n.exit_node ? 'exit node' : '',
                  n.infohub ? 'InfoHub' : '',
                  !n.online && n.last_seen ? `seen ${timeAgo(n.last_seen)}` : '',
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function Stat({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value${warn ? ' warn' : ''}`}>{value}</div>
    </div>
  )
}
