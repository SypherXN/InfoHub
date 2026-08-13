import type { ModulePageProps } from './registry'
import { timeAgo, formatUptime, formatBytes } from '../format'

type AmpInstance = {
  id?: string
  name?: string
  friendly_name?: string
  module?: string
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

export default function AmpPage({ hosts, moduleId = 'amp' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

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
        const instances = data.instances || []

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
              <Stat label="Instances" value={String(data.instance_count ?? 0)} />
              <Stat label="Running" value={String(data.running_count ?? 0)} ok={(data.running_count ?? 0) > 0} />
              <Stat label="Ready" value={String(data.ready_count ?? 0)} />
              <Stat label="Players" value={String(data.players_online ?? 0)} />
            </div>

            <div className="card-grid" style={{ marginTop: 16 }}>
              {instances.length === 0 && <div className="card empty">No instances visible</div>}
              {instances.map((inst) => {
                const title = inst.friendly_name || inst.name || inst.id || 'Instance'
                const bad = inst.state === 'Failed' || inst.suspended
                const ok = inst.state === 'Ready' && !!inst.running
                return (
                  <div key={inst.id || title} className={`card ${bad ? 'stale' : ''}`} style={{ margin: 0 }}>
                    <div className="card-title-row">
                      <strong>{title}</strong>
                      <span className={`badge ${ok ? 'ok' : 'warn'}`}>{inst.state || 'Unknown'}</span>
                    </div>
                    <div className="muted small">
                      {inst.module || 'module?'} · {inst.name || inst.id}
                    </div>
                    <div className="stat-row">
                      <Stat label="CPU" value={fmtPct(inst.cpu_percent)} />
                      <Stat label="Players" value={fmtPlayers(inst.players, inst.players_max)} />
                      <Stat label="Uptime" value={formatUptime(inst.uptime_seconds ?? null)} />
                      <Stat
                        label="Disk"
                        value={
                          typeof inst.disk_usage_mb === 'number'
                            ? formatBytes(inst.disk_usage_mb * 1024 * 1024)
                            : '—'
                        }
                      />
                    </div>
                    {(inst.tps != null || inst.memory_used != null) && (
                      <div className="muted small" style={{ marginTop: 8 }}>
                        {inst.tps != null ? `TPS ${inst.tps.toFixed(1)}` : ''}
                        {inst.tps != null && inst.memory_used != null ? ' · ' : ''}
                        {inst.memory_used != null
                          ? `Mem ${formatBytes(inst.memory_used)}${inst.memory_max ? ` / ${formatBytes(inst.memory_max)}` : ''}`
                          : ''}
                      </div>
                    )}
                  </div>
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
