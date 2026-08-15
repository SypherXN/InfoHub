import { memo } from 'react'
import type { ModulePageProps } from './registry'
import { collectAttention, type AttentionItem } from '../attention'
import { metricNumber, timeAgo, hostState, formatUptime, hostOSLabel } from '../format'
import { WeatherCard } from './WeatherPage'
import { CommuteCard } from './CommutePage'
import { failedServiceNames, hostServices, servicesBadge } from '../services'
import { loadStat, swapStat } from '../hostPressure'
import { hostIPChanges, ipChangeIsRecent } from '../ipChange'

export default memo(function OverviewPage({ hosts, onSelectHost, onOpenHost, dashboard }: ModulePageProps) {
  return (
    <div className="page">
      <header className="page-header">
        <h1>Overview</h1>
        <p className="muted">Tap a host for details</p>
      </header>
      <AttentionCard hosts={hosts} backup={dashboard?.backup} onOpenHost={onOpenHost || onSelectHost} />
      <div className="overview-local">
        <WeatherCard hosts={hosts} />
        <CommuteCard hosts={hosts} />
      </div>
      <div className="card-grid">
        {hosts.length === 0 && <div className="card empty">No hosts enrolled yet</div>}
        {hosts.map((h) => (
          <HostTile key={h.id} host={h} onOpen={() => (onOpenHost || onSelectHost)(h.id)} />
        ))}
      </div>
    </div>
  )
})

function AttentionCard({
  hosts,
  backup,
  onOpenHost,
}: {
  hosts: ModulePageProps['hosts']
  backup?: ModulePageProps['dashboard']['backup']
  onOpenHost: (id: string) => void
}) {
  const items = collectAttention(hosts, backup)
  if (items.length === 0) return null
  const tone = items.some((i) => i.tone === 'error') ? 'error' : 'warn'
  return (
    <div className={`card attention tone-${tone}`}>
      <div className="card-title-row">
        <strong>Needs attention</strong>
        <span className={`badge ${tone}`}>{items.length}</span>
      </div>
      <ul className="plain-list">
        {items.map((item) => (
          <li key={item.id}>
            <AttentionRow item={item} onOpenHost={onOpenHost} />
          </li>
        ))}
      </ul>
    </div>
  )
}

function AttentionRow({ item, onOpenHost }: { item: AttentionItem; onOpenHost: (id: string) => void }) {
  return (
    <button type="button" className="attention-item" onClick={() => onOpenHost(item.hostId)}>
      <span className={item.tone}>{item.title}</span>
      {item.detail ? <span className="muted small"> · {item.detail}</span> : null}
    </button>
  )
}

function HostTile({ host: h, onOpen }: { host: ModulePageProps['hosts'][number]; onOpen: () => void }) {
  const cpu = metricNumber(h.latest, 'cpu.usage_percent')
  const mem = metricNumber(h.latest, 'mem.used_percent')
  const disk = metricNumber(h.latest, 'disk.used_percent')
  const temp = metricNumber(h.latest, 'temp.cpu_celsius')
  const osLabel = hostOSLabel(h) || [h.os, h.arch].filter(Boolean).join('/') || '—'
  const uptime = formatUptime(metricNumber(h.latest, 'host.uptime_seconds'))
  const state = hostState(h.latest)
  const network = (state?.network && typeof state.network === 'object' ? state.network : {}) as {
    local_ipv4?: string
    public_ip?: string
    tailscale?: { ipv4?: string; online?: boolean; available?: boolean }
  }
  const localIP = network.local_ipv4 || (state?.local_ip as string | undefined)
  const tsIP = network.tailscale?.ipv4 || (state?.tailscale_ip as string | undefined)
  const tsOk = !!network.tailscale?.online
  const svc = hostServices(h)
  const badge = servicesBadge(svc)
  const down = failedServiceNames(svc)
  const swap = swapStat(h.latest)
  const load = loadStat(h.latest)
  const ips = hostIPChanges(h)
  const localChanged = ipChangeIsRecent(ips.local)
  const publicChanged = ipChangeIsRecent(ips.public)
  const foot = [
    badge && badge.tone !== 'ok' ? badge.label : '',
    ...down.slice(0, 2),
  ].filter(Boolean).join(' · ')

  return (
    <button
      className={`card host-card ${h.stale ? 'stale' : ''}`}
      aria-label={`Open ${h.hostname}`}
      onClick={onOpen}
    >
      <div className="card-title-row">
        <strong>{h.hostname}</strong>
        <span className={`badge ${h.stale ? 'warn' : 'ok'}`}>{h.stale ? 'Stale' : 'Live'}</span>
      </div>
      <div className="host-card-meta">
        <Slot label="OS" value={osLabel} />
        <Slot label="Uptime" value={uptime} />
        <Slot label="Seen" value={timeAgo(h.last_seen_at)} />
      </div>
      <div className="host-card-stats">
        <Stat label="CPU" value={cpu != null ? `${cpu.toFixed(0)}%` : '—'} />
        <Stat label="RAM" value={mem != null ? `${mem.toFixed(0)}%` : '—'} />
        <Stat label="Disk" value={disk != null ? `${disk.toFixed(0)}%` : '—'} />
        <Stat label="Temp" value={temp != null ? `${temp.toFixed(0)}°C` : '—'} warn={temp != null && temp >= 85} />
        <Stat label="Swap" value={swap?.value || '—'} warn={swap?.warn} />
        <Stat label="Load" value={load?.value || '—'} warn={load?.warn} />
      </div>
      <div className="host-card-net">
        <Slot label="LAN" value={localIP || '—'} warn={localChanged} ip />
        <Slot label="Tailscale" value={tsIP ? `${tsIP}${tsOk ? '' : ' down'}` : '—'} warn={!!tsIP && !tsOk} ip />
        <Slot label="Public" value={network.public_ip || '—'} warn={publicChanged} ip />
      </div>
      <div className={`host-card-foot muted small ${foot ? 'error' : ''}`}>{foot || '\u00a0'}</div>
    </button>
  )
}

function Slot({ label, value, warn, ip }: { label: string; value: string; warn?: boolean; ip?: boolean }) {
  const empty = !value || value === '—'
  return (
    <div className={`host-card-slot-wrap${ip ? ' ip' : ''}`}>
      <div className="muted small">{label}</div>
      <div className={`host-card-slot ${warn ? 'warn' : ''} ${empty ? 'empty' : ''}`}>{value}</div>
    </div>
  )
}

function Stat({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  const empty = !value || value === '—'
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${warn ? 'error' : ''} ${empty ? 'empty' : ''}`}>{value}</div>
    </div>
  )
}
