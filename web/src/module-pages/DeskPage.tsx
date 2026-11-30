import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type ActiveSession = {
  project?: string
  provider?: string | null
  model?: string | null
  variant?: string | null
  agent?: string | null
  busy?: boolean
}

type DeskData = {
  opencode?: {
    up?: boolean
    listen?: string | null
    ports?: number[]
    sessions?: {
      known?: boolean
      open?: number | null
      busy?: number | null
      active?: ActiveSession | null
    }
  }
  openchamber?: {
    up?: boolean
    listen?: string | null
    ports?: number[]
    health?: {
      ok?: boolean
      version?: string | null
      runtime?: string | null
      opencode_ready?: boolean
      opencode_port?: number | null
      error?: string | null
    } | null
  }
  chrome_remote_desktop?: {
    installed?: boolean
    service?: string
    process?: boolean
    state?: string
  }
  ninfer?: {
    up?: boolean
    http?: boolean
    listen?: string | null
    addr?: string | null
    loaded?: boolean
    model_id?: string | null
    expected?: string
    profile?: string | null
  }
}

export default function DeskPage({ hosts, moduleId = 'desk' }: ModulePageProps) {
  const views = hosts
    .map((host) => ({ host, view: host.module_data?.[moduleId] }))
    .filter((row) => row.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Desk</h1>
        <p className="muted">OpenCode, OpenChamber, Chrome Remote Desktop, and local NInfer</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          Desk is not reporting yet. Install <code>modules/desk</code> on the Windows PC and enable it in Settings.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as DeskData
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="chart-grid">
              <ServiceCard title="OpenCode" up={data.opencode?.up} listen={data.opencode?.listen} detail={openCodeDetail(data)} />
              <ServiceCard title="OpenChamber" up={data.openchamber?.up} listen={data.openchamber?.listen} detail={chamberDetail(data)} />
              <ServiceCard title="Chrome Remote Desktop" up={data.chrome_remote_desktop?.state === 'online'} listen={null} detail={crdDetail(data)} hideListen />
              <ServiceCard title="NInfer" up={data.ninfer?.up} listen={data.ninfer?.listen} detail={ninferDetail(data)} />
            </div>
            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

function ServiceCard({
  title,
  up,
  listen,
  detail,
  hideListen,
}: {
  title: string
  up?: boolean
  listen?: string | null
  detail: string
  hideListen?: boolean
}) {
  return (
    <div className="card" style={{ margin: 0 }}>
      <div className="card-title-row">
        <strong>{title}</strong>
        <span className={`badge ${up ? 'ok' : 'warn'}`}>{up ? 'Up' : 'Down'}</span>
      </div>
      <div className="stat-value" style={{ fontSize: '1.05rem' }}>{detail}</div>
      {!hideListen && <div className="muted small" style={{ marginTop: 8 }}>{listenText(listen)}</div>}
    </div>
  )
}

function listenText(listen?: string | null): string {
  if (listen === 'loopback') return 'Listening on loopback'
  if (listen === 'leak') return 'Listening off this PC'
  return 'Not listening'
}

function openCodeDetail(data: DeskData): string {
  const sessions = data.opencode?.sessions
  if (!data.opencode?.up && !sessions?.known) return 'Not running'
  if (!sessions?.known) return 'Running · sessions unavailable'
  const open = sessions.open ?? 0
  const busy = sessions.busy ?? 0
  const active = sessions.active
  const who = [active?.project, active?.provider, active?.model].filter(Boolean).join(' · ')
  const state = active ? (active.busy ? 'busy' : 'idle') : 'no open session'
  return `${open} open · ${busy} busy${who ? ` · ${who}` : ''} · ${state}`
}

function chamberDetail(data: DeskData): string {
  const health = data.openchamber?.health
  if (!data.openchamber?.up && !health?.ok) return 'Not running'
  const version = health?.version ? `v${health.version}` : 'version unknown'
  const ready = health?.opencode_ready ? 'OpenCode ready' : 'OpenCode not ready'
  return [version, health?.runtime, ready, health?.error].filter(Boolean).join(' · ')
}

function crdDetail(data: DeskData): string {
  const crd = data.chrome_remote_desktop
  if (!crd?.installed || crd.state === 'missing') return 'Not installed'
  if (crd.state === 'online') return 'Service running'
  if (crd.state === 'stopped') return 'Installed, service stopped'
  return crd.service || 'Unknown'
}

function ninferDetail(data: DeskData): string {
  const ninfer = data.ninfer
  if (!ninfer?.up) return 'Not running'
  const name = ninfer.model_id || 'model unknown'
  if (ninfer.loaded) return [name, ninfer.profile].filter(Boolean).join(' · ')
  return `${name} · expected ${ninfer.expected || 'qwen3.8-27b'}`
}
