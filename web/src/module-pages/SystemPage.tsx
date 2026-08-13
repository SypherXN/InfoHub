import { useEffect, useState } from 'react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts'
import { client, type HistorySample } from '../api'
import type { ModulePageProps } from './registry'
import { metricNumber, formatBytes, timeAgo, hostState } from '../format'

type TempEntry = {
  key?: string
  celsius?: number
  high?: number
  critical?: number
}

type TailscalePeer = {
  hostname?: string
  dns_name?: string
  os?: string
  online?: boolean
  active?: boolean
  ipv4?: string
  ipv6?: string
  exit_node?: boolean
  relay?: string
  cur_addr?: string
  last_seen?: string
}

type TailscaleState = {
  available?: boolean
  online?: boolean
  backend_state?: string
  ipv4?: string
  ipv6?: string
  dns_name?: string
  hostname?: string
  tailnet?: string
  peer_count?: number
  peer_online_count?: number
  exit_node?: boolean
  health?: string[]
  error?: string
  peers?: TailscalePeer[]
}

type NetworkState = {
  local_ipv4?: string
  local_ipv6?: string
  public_ip?: string
  tailscale_ip?: string
  tailscale?: TailscaleState
}

export default function SystemPage({ hosts, selectedHostId, onSelectHost }: ModulePageProps) {
  const host = hosts.find((h) => h.id === selectedHostId) || hosts[0]
  const [cpuHistory, setCpuHistory] = useState<HistorySample[]>([])
  const [memHistory, setMemHistory] = useState<HistorySample[]>([])
  const [tempHistory, setTempHistory] = useState<HistorySample[]>([])

  useEffect(() => {
    if (!host) return
    let cancelled = false
    ;(async () => {
      try {
        const [cpu, mem] = await Promise.all([
          client.history(host.id, 'cpu.usage_percent'),
          client.history(host.id, 'mem.used_percent'),
        ])
        let temp: { samples: HistorySample[] } = { samples: [] }
        try {
          temp = await client.history(host.id, 'temp.cpu_celsius')
          if (!temp.samples.length) {
            temp = await client.history(host.id, 'temp.max_celsius')
          }
        } catch {
          try {
            temp = await client.history(host.id, 'temp.max_celsius')
          } catch {
            temp = { samples: [] }
          }
        }
        if (!cancelled) {
          setCpuHistory(cpu.samples)
          setMemHistory(mem.samples)
          setTempHistory(temp.samples)
        }
      } catch {
        if (!cancelled) {
          setCpuHistory([])
          setMemHistory([])
          setTempHistory([])
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [host?.id])

  if (!host) {
    return (
      <div className="page">
        <header className="page-header"><h1>System</h1></header>
        <div className="card empty">Enroll an agent to see telemetry</div>
      </div>
    )
  }

  const chartCpu = downsample(cpuHistory, 96).map((s) => ({
    t: new Date(s.observed_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }),
    v: Number(s.value.toFixed(1)),
  }))
  const chartMem = downsample(memHistory, 96).map((s) => ({
    t: new Date(s.observed_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }),
    v: Number(s.value.toFixed(1)),
  }))
  const chartTemp = downsample(tempHistory, 96).map((s) => ({
    t: new Date(s.observed_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }),
    v: Number(s.value.toFixed(1)),
  }))

  const cpuTemp = metricNumber(host.latest, 'temp.cpu_celsius')
  const maxTemp = metricNumber(host.latest, 'temp.max_celsius')
  const displayTemp = cpuTemp ?? maxTemp
  const state = hostState(host.latest)
  const temps = (Array.isArray(state?.temperatures) ? state!.temperatures : []) as TempEntry[]
  const network = (state?.network && typeof state.network === 'object'
    ? state.network
    : {}) as NetworkState
  const tailscale = (network.tailscale || {}) as TailscaleState
  const localIP = String(network.local_ipv4 || state?.local_ip || '—')
  const publicIP = String(network.public_ip || state?.public_ip || '—')
  const tsIP = String(tailscale.ipv4 || network.tailscale_ip || state?.tailscale_ip || '—')
  const tsOnline = !!tailscale.online
  const tsAvailable = !!tailscale.available

  return (
    <div className="page">
      <header className="page-header">
        <h1>System</h1>
        <div className="host-switcher no-swipe">
          {hosts.map((h) => (
            <button
              key={h.id}
              className={h.id === host.id ? 'chip active' : 'chip'}
              onClick={() => onSelectHost(h.id)}
            >
              {h.hostname}
            </button>
          ))}
        </div>
      </header>

      <div className={`card ${host.stale ? 'stale' : ''}`}>
        <div className="card-title-row">
          <strong>{host.hostname}</strong>
          <span className={`badge ${host.stale ? 'warn' : 'ok'}`}>{host.stale ? 'Stale' : 'Live'} · {timeAgo(host.last_seen_at)}</span>
        </div>
        <div className="stat-row">
          <Metric label="CPU" value={`${fmt(metricNumber(host.latest, 'cpu.usage_percent'))}%`} />
          <Metric label="RAM" value={`${fmt(metricNumber(host.latest, 'mem.used_percent'))}%`} />
          <Metric label="Disk" value={`${fmt(metricNumber(host.latest, 'disk.used_percent'))}%`} />
          <Metric
            label="Temp"
            value={displayTemp == null ? '—' : `${displayTemp.toFixed(0)}°C`}
            warn={displayTemp != null && displayTemp >= 85}
          />
        </div>
        <div className="muted small" style={{ marginTop: 12 }}>
          Mem {formatBytes(metricNumber(host.latest, 'mem.used_bytes'))} / {formatBytes(metricNumber(host.latest, 'mem.total_bytes'))}
          {' · '}
          Disk {formatBytes(metricNumber(host.latest, 'disk.used_bytes'))} / {formatBytes(metricNumber(host.latest, 'disk.total_bytes'))}
          {maxTemp != null && cpuTemp != null && maxTemp !== cpuTemp
            ? ` · Max ${maxTemp.toFixed(0)}°C`
            : ''}
        </div>
      </div>

      <div className="card">
        <div className="card-title-row">
          <strong>Network</strong>
          <span className={`badge ${tsAvailable && tsOnline ? 'ok' : tsAvailable ? 'warn' : 'warn'}`}>
            {tsAvailable ? (tsOnline ? 'Tailscale up' : `Tailscale ${tailscale.backend_state || 'down'}`) : 'No Tailscale'}
          </span>
        </div>
        <div className="stat-row">
          <Metric label="Local" value={localIP} />
          <Metric label="Tailscale" value={tsIP} />
          <Metric label="Public" value={publicIP} />
          <Metric
            label="Peers"
            value={
              typeof tailscale.peer_online_count === 'number'
                ? `${tailscale.peer_online_count}/${tailscale.peer_count ?? '—'}`
                : '—'
            }
          />
        </div>
        <div className="muted small" style={{ marginTop: 12 }}>
          {tailscale.dns_name || tailscale.hostname || '—'}
          {tailscale.tailnet ? ` · ${tailscale.tailnet}` : ''}
          {tailscale.exit_node ? ' · exit node' : ''}
          {network.local_ipv6 ? ` · local v6 ${network.local_ipv6}` : ''}
        </div>
        {(tailscale.health || []).length > 0 && (
          <ul className="plain-list" style={{ marginTop: 8 }}>
            {(tailscale.health || []).slice(0, 4).map((h, i) => (
              <li key={`${h}-${i}`} className="error">{h}</li>
            ))}
          </ul>
        )}
        {(tailscale.peers || []).length > 0 && (
          <div style={{ marginTop: 12 }}>
            <div className="card-title-row"><strong>Tailscale peers</strong></div>
            <ul className="plain-list">
              {(tailscale.peers || []).slice(0, 24).map((p) => (
                <li key={`${p.dns_name || p.hostname}-${p.ipv4 || ''}`}>
                  <span className={`badge ${p.online ? 'ok' : 'warn'}`} style={{ marginRight: 8 }}>
                    {p.online ? (p.active ? 'Active' : 'Online') : 'Offline'}
                  </span>
                  <strong>{p.hostname || p.dns_name || 'peer'}</strong>
                  <span className="muted small">
                    {p.ipv4 ? ` · ${p.ipv4}` : ''}
                    {p.os ? ` · ${p.os}` : ''}
                    {p.relay ? ` · via ${p.relay}` : ''}
                    {p.exit_node ? ' · exit' : ''}
                    {!p.online && p.last_seen ? ` · seen ${timeAgo(p.last_seen)}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {tailscale.error && !tsAvailable && (
          <p className="muted small" style={{ marginTop: 8 }}>{tailscale.error}</p>
        )}
      </div>

      {temps.length > 0 && (
        <div className="card">
          <div className="card-title-row"><strong>Sensors</strong></div>
          <ul className="plain-list">
            {temps.slice(0, 12).map((t) => (
              <li key={t.key}>
                {t.key || 'sensor'}: {t.celsius != null ? `${Number(t.celsius).toFixed(1)}°C` : '—'}
                {t.high ? <span className="muted small"> · high {Number(t.high).toFixed(0)}°C</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="chart-grid">
        <ChartCard title="CPU % (7d)" data={chartCpu} color="#5b8cff" domain={[0, 100]} />
        <ChartCard title="RAM % (7d)" data={chartMem} color="#3ecf8e" domain={[0, 100]} />
        <ChartCard title="Temp °C (7d)" data={chartTemp} color="#f0a05a" domain={['auto', 'auto']} />
      </div>
    </div>
  )
}

function Metric({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${warn ? 'error' : ''}`}>{value}</div>
    </div>
  )
}

function ChartCard({
  title,
  data,
  color,
  domain,
}: {
  title: string
  data: { t: string; v: number }[]
  color: string
  domain: [number | string, number | string]
}) {
  return (
    <div className="card chart-card no-swipe">
      <div className="card-title-row"><strong>{title}</strong></div>
      <div className="chart-wrap">
        {data.length === 0 ? (
          <div className="muted">No history yet</div>
        ) : (
          <ResponsiveContainer width="100%" height={180}>
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
              <XAxis dataKey="t" hide />
              <YAxis domain={domain} width={36} stroke="#8b93a7" />
              <Tooltip />
              <Line type="monotone" dataKey="v" stroke={color} dot={false} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  )
}

function fmt(n: number | null) {
  return n == null ? '—' : n.toFixed(0)
}

function downsample(samples: HistorySample[], max: number) {
  if (samples.length <= max) return samples
  const step = Math.ceil(samples.length / max)
  return samples.filter((_, i) => i % step === 0)
}
