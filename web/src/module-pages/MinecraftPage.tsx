import type { HostSummary, ModuleDataView } from '../api'
import type { ModulePageProps } from './registry'
import { formatBytes, formatUptime, timeAgo } from '../format'

const DEFAULT_MOTD = "Wong's Private Factions"

type MinecraftData = {
  source?: string
  fetched_at?: string
  server?: {
    up?: boolean
    host?: string | null
    port?: number | null
    version?: string | null
    protocol?: number | null
    motd?: string | null
    latency_ms?: number | null
    error?: string | null
  } | null
  players?: {
    online?: number | null
    max?: number | null
    names?: string[] | null
  } | null
  process?: {
    running?: boolean
    pid?: number | null
    uptime_seconds?: number | null
    memory_mb?: number | null
  } | null
  logs?: {
    errors_recent?: number | null
    warnings_recent?: number | null
    cant_keep_up_recent?: number | null
    last_error?: string | null
    age_seconds?: number | null
  } | null
  crashes?: {
    count?: number
    latest_at?: string | null
  } | null
  activity?: ActivityEvent[] | null
}

type ActivityEvent = {
  at?: string | null
  type?: string
  player?: string
  text?: string
}

export default function MinecraftPage({ hosts, moduleId = 'minecraft' }: ModulePageProps) {
  const views = hosts
    .map((host) => ({ host, view: host.module_data?.[moduleId] }))
    .filter((row) => row.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Minecraft</h1>
        <p className="muted">Paper-fork Sakura Factions server on mcf-server</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          Minecraft is not reporting yet. Install the minecraft module on the server host and enable it in
          Settings.
        </div>
      )}

      {views.map(({ host, view }) => (
        <MinecraftCard key={host.id} host={host} view={view!} />
      ))}
    </div>
  )
}

function MinecraftCard({ host, view }: { host: HostSummary; view: ModuleDataView }) {
  const data = (view.data || {}) as MinecraftData
  const server = data.server
  const up = server?.up === true
  const tone = view.quality === 'ok' && !view.stale ? 'ok' : 'warn'

  const online = numberOrNull(data.players?.online)
  const max = numberOrNull(data.players?.max)
  const names = Array.isArray(data.players?.names) ? data.players!.names!.filter(Boolean) : []

  const errors = numberOrNull(data.logs?.errors_recent)
  const warnings = numberOrNull(data.logs?.warnings_recent)
  const overload = numberOrNull(data.logs?.cant_keep_up_recent)
  const crashCount = numberOrNull(data.crashes?.count)

  const activity = Array.isArray(data.activity)
    ? data.activity.filter(
        (e): e is ActivityEvent =>
          !!e && typeof e.player === 'string' && ['join', 'leave', 'chat'].includes(e.type || ''),
      )
    : []

  const processKnown = typeof data.process?.running === 'boolean'
  const memoryMb = numberOrNull(data.process?.memory_mb)

  const address = `${server?.host || host.hostname}${server?.port != null ? `:${server.port}` : ''}`
  const versionLine = [
    server?.version || 'version unknown',
    server?.protocol != null ? `protocol ${server.protocol}` : '',
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <>
      <div className={`card ${view.stale ? 'stale' : ''}`}>
        <div className="card-title-row">
          <strong>{host.hostname}</strong>
          <span className={`badge ${tone}`}>
            {view.quality || 'unknown'} · {timeAgo(view.observed_at || '')}
          </span>
        </div>

        <div className="card-title-row" style={{ marginTop: 12, marginBottom: 0 }}>
          <div style={{ minWidth: 0 }}>
            <div className="big" style={{ fontSize: '1.5rem', lineHeight: 1.2 }}>
              {motdText(server?.motd)}
            </div>
            <div className="muted small">
              {address} · {versionLine}
            </div>
          </div>
          <span
            className={`badge ${up ? 'ok' : 'error'}`}
            style={{ fontSize: '1rem', padding: '6px 14px', whiteSpace: 'nowrap' }}
          >
            {up ? 'Online' : 'Offline'}
          </span>
        </div>

        <div className="stat-row" style={{ marginTop: 16 }}>
          <Stat label="Players" value={online == null ? '—' : `${online}/${max ?? '—'}`} />
          <Stat label="Latency" value={latencyText(server?.latency_ms)} />
          <Stat
            label="Process"
            value={processKnown ? (data.process!.running ? 'Running' : 'Stopped') : '—'}
            ok={processKnown ? !!data.process!.running : undefined}
          />
          <Stat
            label="Uptime"
            value={formatUptime(numberOrNull(data.process?.uptime_seconds))}
          />
          <Stat label="Memory" value={memoryMb == null ? '—' : formatBytes(memoryMb * 1024 * 1024)} />
        </div>

        {server?.error && <p className="error" style={{ marginTop: 12 }}>{server.error}</p>}
        {view.error && view.error !== server?.error && (
          <p className="error" style={{ marginTop: 8 }}>{view.error}</p>
        )}
      </div>

      <div className="card-grid" style={{ marginTop: 12 }}>
        <div className="card" style={{ margin: 0 }}>
          <div className="card-title-row">
            <strong>Players</strong>
            <span className="muted small">{online == null ? 'unknown' : `${online}/${max ?? '—'}`}</span>
          </div>
          {names.length > 0 ? (
            <div className="amp-player-list">
              {names.map((name, i) => (
                <span key={`${name}:${i}`} className="amp-player-chip">
                  {name}
                </span>
              ))}
            </div>
          ) : (
            <p className="muted" style={{ marginBottom: 0 }}>
              {playersMessage(up, online)}
            </p>
          )}
        </div>

        <div className="card" style={{ margin: 0 }}>
          <div className="card-title-row">
            <strong>Log health</strong>
            <span className={`badge ${logTone(errors, warnings, overload)}`}>
              {logLabel(errors, warnings, overload)}
            </span>
          </div>
          <div className="stat-row" style={{ marginTop: 0 }}>
            <Stat label="Errors" value={countText(errors)} ok={errors == null ? undefined : errors === 0} />
            <Stat
              label="Warnings"
              value={countText(warnings)}
              ok={warnings == null ? undefined : warnings === 0}
            />
            <Stat
              label="Can't keep up"
              value={countText(overload)}
              ok={overload == null ? undefined : overload === 0}
            />
          </div>
          {data.logs?.last_error ? (
            <>
              <div className="muted small" style={{ marginTop: 10 }}>
                Last error · log updated {ageText(data.logs.age_seconds)}
              </div>
              <div className="code-block code-inline">{data.logs.last_error}</div>
            </>
          ) : (
            <p className="muted small" style={{ marginTop: 10, marginBottom: 0 }}>
              {errors == null ? 'Logs not reported' : 'No recent errors logged'}
            </p>
          )}
        </div>

        <div className="card" style={{ margin: 0 }}>
          <div className="card-title-row">
            <strong>Crash reports</strong>
            <span className={`badge ${crashCount === 0 ? 'ok' : 'error'}`}>
              {crashCount === 0 ? 'None' : 'Reported'}
            </span>
          </div>
          <div className="stat-value">{countText(crashCount)}</div>
          <div className="muted small" style={{ marginTop: 8 }}>
            {crashText(crashCount, data.crashes?.latest_at)}
          </div>
        </div>
      </div>

      <ActivityCard
        title="Player joins & leaves"
        events={activity.filter((event) => event.type !== 'chat')}
        emptyMessage="No recent player joins or leaves in the log"
      />
      <ActivityCard
        title="Chat"
        events={activity.filter((event) => event.type === 'chat')}
        emptyMessage="No recent chat messages in the log"
      />
    </>
  )
}

function ActivityCard({ title, events, emptyMessage }: {
  title: string
  events: ActivityEvent[]
  emptyMessage: string
}) {
  return (
    <section className="card" aria-label={title} style={{ marginTop: 12 }}>
      <h2 className="card-title-row" style={{ marginTop: 0, fontSize: 'inherit' }}>{title}</h2>
      {events.length > 0 ? (
        <ul className="list" role="list" style={{ margin: 0, padding: 0, listStyle: 'none', overflowWrap: 'anywhere' }}>
          {events.map((event, i) => (
            <li key={`${event.at ?? ''}:${i}`} style={{ padding: '4px 0' }}>
              <span className="muted small">{activityTime(event.at)}</span>{' '}
              <strong>{event.player}</strong>
              {event.type === 'chat' ? (
                <>: {typeof event.text === 'string' ? event.text : ''}</>
              ) : (
                <>
                  {' '}
                  <span className={`badge ${event.type === 'join' ? 'ok' : 'warn'}`}>
                    {event.type === 'join' ? 'joined' : 'left'}
                  </span>
                </>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted" style={{ marginBottom: 0 }}>{emptyMessage}</p>
      )}
    </section>
  )
}

function activityTime(at?: string | null): string {
  if (!at) return '--:--'
  const date = new Date(at)
  if (Number.isNaN(date.getTime())) return '--:--'
  return date.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function Stat({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${ok === false ? 'error' : ''}`}>{value}</div>
    </div>
  )
}

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' && !Number.isNaN(value) ? value : null
}

function countText(value: number | null): string {
  return value == null ? '—' : String(value)
}

function latencyText(ms?: number | null): string {
  return ms == null || Number.isNaN(ms) ? '—' : `${Math.round(ms)} ms`
}

function ageText(seconds?: number | null): string {
  if (seconds == null || Number.isNaN(seconds)) return ''
  const s = Math.max(0, Math.floor(seconds))
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

function motdText(raw?: string | null): string {
  const clean = (raw || '').replace(/§[0-9a-fk-orx]/gi, '').trim()
  return clean || DEFAULT_MOTD
}

function playersMessage(up: boolean, online: number | null): string {
  if (!up) return 'Server is offline'
  if (online == null) return 'Player count not reported'
  if (online === 0) return 'Nobody online'
  return 'Names not reported'
}

function logTone(errors: number | null, warnings: number | null, overload: number | null): string {
  if (errors == null && warnings == null && overload == null) return 'warn'
  if ((errors ?? 0) > 0) return 'error'
  if ((overload ?? 0) > 0) return 'warn'
  if ((warnings ?? 0) > 0) return 'warn'
  return 'ok'
}

function logLabel(errors: number | null, warnings: number | null, overload: number | null): string {
  if (errors == null && warnings == null && overload == null) return 'Unknown'
  if ((errors ?? 0) > 0) return 'Errors'
  if ((overload ?? 0) > 0) return 'Lag'
  if ((warnings ?? 0) > 0) return 'Warnings'
  return 'Clean'
}

function crashText(count: number | null, latestAt?: string | null): string {
  if (count == null) return 'Crashes not reported'
  if (count === 0) return 'No crash reports found'
  if (!latestAt) return 'Latest time not reported'
  return `Latest ${timeAgo(latestAt)}`
}
