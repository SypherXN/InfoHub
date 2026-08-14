import { useEffect, useMemo, useRef, useState } from 'react'
import type { ModulePageProps } from './registry'
import { formatAmpMemory, gameInstances, isMinecraftModule, sortActiveFirst } from '../ampInstances'
import { timeAgo, formatUptime, formatBytes } from '../format'

type AmpPlayer = {
  name?: string
  id?: string
  ping?: number
}

type AmpConsoleLine = {
  ts?: string | null
  source?: string
  type?: string
  text?: string
}

type AmpPort = {
  name?: string
  port?: number
  protocol?: string
  listening?: boolean | null
}

export type AmpInstance = {
  id?: string
  name?: string
  friendly_name?: string
  module?: string
  module_display?: string | null
  running?: boolean
  suspended?: boolean
  state?: string
  uptime_seconds?: number | null
  disk_usage_mb?: number | null
  cpu_percent?: number | null
  memory_used?: number | null
  memory_max?: number | null
  players?: number | null
  players_max?: number | null
  tps?: number | null
  ports?: AmpPort[]
  update_available?: boolean
  online?: AmpPlayer[]
  console?: AmpConsoleLine[]
  console_source?: string | null
  detail_error?: string | null
}

type AmpData = {
  base_url?: string
  fetched_at?: string
  mode?: string
  module_name?: string | null
  instance_count?: number
  running_count?: number
  ready_count?: number
  players_online?: number
  instances?: AmpInstance[]
}

function instanceKey(hostId: string, inst: AmpInstance): string {
  return `${hostId}:${inst.id || inst.name || inst.friendly_name || 'instance'}`
}

export default function AmpPage({ hosts, moduleId = 'amp' }: ModulePageProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  const selected = useMemo(() => {
    if (!selectedKey) return null
    for (const { host, view } of views) {
      const data = (view?.data || {}) as AmpData
      const instances = sortActiveFirst(gameInstances(data.instances))
      const inst = instances.find((i) => instanceKey(host.id, i) === selectedKey)
      if (inst) return { host, view, inst }
    }
    return null
  }, [selectedKey, views])

  useEffect(() => {
    if (selectedKey && !selected) setSelectedKey(null)
  }, [selectedKey, selected])

  if (selected) {
    return (
      <AmpInstanceDetail
        hostname={selected.host.hostname}
        observedAt={selected.view?.observed_at || ''}
        stale={!!selected.view?.stale}
        inst={selected.inst}
        onBack={() => setSelectedKey(null)}
      />
    )
  }

  return (
    <div className="page">
      <header className="page-header">
        <h1>AMP</h1>
        <p className="muted">CubeCoders AMP game server panel status</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          AMP module not reporting yet. Install it on the AMP host, create a monitoring user, set
          <code> config.json </code> or <code>AMP_*</code> env vars, then enable the module.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as AmpData
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        const instances = sortActiveFirst(gameInstances(data.instances))
        const runningCount = instances.filter((i) => i.running).length
        const readyCount = instances.filter((i) => i.state === 'Ready').length
        const playersOnline = instances.reduce(
          (sum, i) => sum + (typeof i.players === 'number' ? i.players : 0),
          0,
        )

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">
              {data.base_url || 'unknown URL'} · {data.mode || 'unknown'} mode
              {data.module_name ? ` · ${data.module_name}` : ''}
            </div>

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="Servers" value={String(instances.length)} />
              <Stat label="Running" value={String(runningCount)} ok={runningCount > 0} />
              <Stat label="Ready" value={String(readyCount)} />
              <Stat label="Players" value={String(playersOnline)} />
            </div>

            <div className="card-grid" style={{ marginTop: 16 }}>
              {instances.length === 0 && <div className="card empty">No instances visible</div>}
              {instances.map((inst) => {
                const title = inst.friendly_name || inst.name || inst.id || 'Instance'
                const bad = inst.state === 'Failed' || inst.suspended
                return (
                  <button
                    key={inst.id || title}
                    type="button"
                    className={`card ${bad ? 'stale' : ''}`}
                    style={{ margin: 0 }}
                    aria-label={`Open ${title}`}
                    onClick={() => setSelectedKey(instanceKey(host.id, inst))}
                  >
                    <div className="card-title-row">
                      <strong>{title}</strong>
                      <InstanceBadges inst={inst} />
                    </div>
                    <div className="muted small">
                      {inst.module_display || inst.module || 'module?'} · {inst.name || inst.id}
                    </div>
                    <InstanceStats inst={inst} />
                  </button>
                )
              })}
            </div>

            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

export function AmpInstanceDetail({
  hostname,
  observedAt,
  stale,
  inst,
  onBack,
  backLabel = '← Servers',
  backAriaLabel = 'Back to servers',
}: {
  hostname: string
  observedAt: string
  stale: boolean
  inst: AmpInstance
  onBack: () => void
  backLabel?: string
  backAriaLabel?: string
}) {
  const title = inst.friendly_name || inst.name || inst.id || 'Instance'
  const online = inst.online || []
  const consoleLines = inst.console || []
  const scroller = useRef<HTMLPreElement>(null)

  useEffect(() => {
    const el = scroller.current
    if (el) el.scrollTop = el.scrollHeight
  }, [consoleLines])

  return (
    <div className="page">
      <header className="page-header">
        <div className="btn-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn" onClick={onBack} aria-label={backAriaLabel}>
            {backLabel}
          </button>
        </div>
        <div className="card-title-row" style={{ marginTop: 12, marginBottom: 0 }}>
          <h1 style={{ margin: 0 }}>{title}</h1>
          <InstanceBadges inst={inst} />
        </div>
        <p className="muted">
          {hostname}
          {inst.name ? ` · ${inst.name}` : ''}
          {inst.module_display || inst.module ? ` · ${inst.module_display || inst.module}` : ''}
          {observedAt ? ` · ${timeAgo(observedAt)}` : ''}
          {stale ? ' · stale' : ''}
        </p>
      </header>

      <div className={`card ${stale ? 'stale' : ''}`}>
        <InstanceStats inst={inst} compact />
      </div>

      <PortsCard ports={inst.ports} />

      <div className="card">
        <div className="card-title-row">
          <strong>Who is online</strong>
          <span className="muted small">
            {online.length > 0 ? `${online.length}` : fmtPlayers(inst.players, inst.players_max)}
          </span>
        </div>
        {online.length > 0 ? (
          <div className="amp-player-list">
            {online.map((p) => (
              <span key={`${p.id || ''}:${p.name}`} className="amp-player-chip">
                {p.name || p.id || 'player'}
                {typeof p.ping === 'number' ? ` · ${p.ping}ms` : ''}
              </span>
            ))}
          </div>
        ) : (
          <p className="muted" style={{ marginBottom: 0 }}>
            {onlineMessage(inst)}
          </p>
        )}
      </div>

      <div className="card no-swipe">
        <div className="card-title-row">
          <strong>Console</strong>
          <span className="muted small">{consoleCaption(inst)}</span>
        </div>
        {consoleLines.length === 0 ? (
          <p className="muted" style={{ marginBottom: 0 }}>
            {inst.detail_error
              ? inst.detail_error
              : inst.running
                ? 'No recent console output. Enable Read Console on this instance in the AMP monitoring role.'
                : 'No saved console lines while this instance is stopped.'}
          </p>
        ) : (
          <pre ref={scroller} className="amp-console" tabIndex={0}>
            {consoleLines.map((line, i) => (
              <span key={i} className={`amp-console-line ${consoleTone(line)}`}>
                {line.text}
                {'\n'}
              </span>
            ))}
          </pre>
        )}
      </div>
    </div>
  )
}

function InstanceBadges({ inst }: { inst: AmpInstance }) {
  const ok = inst.state === 'Ready' && !!inst.running
  const bad = inst.state === 'Failed' || inst.suspended
  return (
    <span className="amp-badges">
      {inst.update_available ? <span className="badge warn">Update</span> : null}
      <span className={`badge ${bad ? 'error' : ok ? 'ok' : 'warn'}`}>{inst.state || 'Unknown'}</span>
    </span>
  )
}

function InstanceStats({ inst, compact }: { inst: AmpInstance; compact?: boolean }) {
  const onlineCount = inst.online?.length
  const minecraft = isMinecraftModule(inst)
  return (
    <div className="stat-row" style={compact ? { marginTop: 0 } : undefined}>
      <Stat label="CPU" value={fmtPct(inst.cpu_percent)} />
      <Stat
        label="Players"
        value={
          typeof onlineCount === 'number' && onlineCount > 0
            ? String(onlineCount)
            : fmtPlayers(inst.players, inst.players_max)
        }
      />
      <Stat label="Memory" value={formatAmpMemory(inst.memory_used, inst.memory_max, formatBytes)} />
      <Stat label="Uptime" value={formatUptime(inst.uptime_seconds ?? null)} />
      <Stat
        label="Disk"
        value={
          typeof inst.disk_usage_mb === 'number' ? formatBytes(inst.disk_usage_mb * 1024 * 1024) : '—'
        }
      />
      {minecraft || inst.tps != null ? (
        <Stat label="TPS" value={typeof inst.tps === 'number' ? inst.tps.toFixed(1) : '—'} />
      ) : null}
    </div>
  )
}

function PortsCard({ ports }: { ports?: AmpPort[] }) {
  const rows = (ports || []).filter((p) => typeof p.port === 'number')
  if (rows.length === 0) return null
  return (
    <div className="card">
      <div className="card-title-row">
        <strong>Ports</strong>
      </div>
      <div className="amp-port-list">
        {rows.map((p) => (
          <div key={`${p.name}:${p.port}:${p.protocol || ''}`} className="amp-port-row">
            <div>
              <div className="addr-value">{p.port}</div>
              <div className="muted small">
                {[p.name, p.protocol].filter(Boolean).join(' · ')}
              </div>
            </div>
            {p.listening === true ? <span className="badge ok">listening</span> : null}
            {p.listening === false ? <span className="badge warn">closed</span> : null}
          </div>
        ))}
      </div>
    </div>
  )
}

function onlineMessage(inst: AmpInstance): string {
  if (!inst.running) return 'Server is stopped'
  const count = typeof inst.players === 'number' ? inst.players : 0
  if (count > 0) return `${fmtPlayers(inst.players, inst.players_max)} — names not reported by this game module`
  return 'Nobody online'
}

function consoleCaption(inst: AmpInstance): string {
  if (inst.console_source === 'amp') return 'AMP'
  if (inst.console_source === 'game_log') return 'game log'
  if (inst.console_source === 'amp_log') return 'AMP service log'
  return inst.running ? 'AMP' : 'saved'
}

function consoleTone(line: AmpConsoleLine): string {
  const kind = `${line.type || ''} ${line.text || ''}`.toLowerCase()
  if (kind.includes('error') || kind.includes('exception') || kind.includes('fail')) return 'error'
  if (kind.includes('warn')) return 'warn'
  if (kind.includes('chat')) return 'chat'
  return ''
}

function Stat({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${ok === false ? 'error' : ''}`}>{value}</div>
    </div>
  )
}

function fmtPct(n: number | null | undefined): string {
  return typeof n === 'number' ? `${n.toFixed(0)}%` : '—'
}

function fmtPlayers(cur: number | null | undefined, max: number | null | undefined): string {
  if (typeof cur !== 'number') return '—'
  if (typeof max === 'number') return `${cur.toFixed(0)}/${max.toFixed(0)}`
  return `${cur.toFixed(0)}`
}
