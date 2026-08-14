import type { HostSummary, ModuleDataView } from '../api'
import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type Leg = {
  duration_min?: number | null
  duration_typical_min?: number | null
  delay_min?: number | null
  distance_mi?: number | null
  summary?: string | null
  traffic?: boolean
}

type CommuteData = {
  source?: string
  traffic?: boolean
  origin_label?: string
  destination_label?: string
  outbound?: Leg | null
  inbound?: Leg | null
}

export function pickCommute(hosts: HostSummary[]): { host: HostSummary; view: ModuleDataView } | null {
  const enabled = hosts.filter((h) => (h.modules || []).some((m) => m.id === 'commute' && m.enabled))
  for (const h of enabled) {
    const view = h.module_data?.commute
    if (view) return { host: h, view }
  }
  return null
}

function minutesLabel(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return '—'
  const m = Math.max(1, Math.round(n))
  if (m >= 60) {
    const h = Math.floor(m / 60)
    const rest = m % 60
    return rest ? `${h}h ${rest}m` : `${h}h`
  }
  return `${m} min`
}

function delayNote(leg?: Leg | null): string {
  if (!leg || leg.delay_min == null || leg.delay_min < 1) return ''
  return `+${Math.round(leg.delay_min)} vs typical`
}

export function CommuteCard({ hosts }: { hosts: HostSummary[] }) {
  const picked = pickCommute(hosts)
  if (!picked) return null
  const { view } = picked
  const data = (view.data || {}) as CommuteData
  const from = data.origin_label || 'Home'
  const to = data.destination_label || 'JSC'
  const out = data.outbound
  const inn = data.inbound
  const tone = view.quality === 'ok' && !view.stale ? 'ok' : 'warn'
  const via = [out?.summary, inn?.summary].filter((s, i, a) => s && a.indexOf(s) === i).join(' / ')
  const miles = out?.distance_mi ?? inn?.distance_mi
  const traffic = data.traffic ? 'live traffic' : 'typical drive'
  return (
    <div className={`card ${view.stale ? 'stale' : ''}`} style={{ marginBottom: 12 }}>
      <div className="card-title-row">
        <strong>Commute</strong>
        <span className={`badge ${tone}`}>{timeAgo(view.observed_at)}</span>
      </div>
      <div className="summary-strip" style={{ marginTop: 12 }}>
        <div>
          <div className="muted small">To {to}</div>
          <div className={`big ${out?.delay_min && out.delay_min >= 4 ? 'error' : ''}`}>{minutesLabel(out?.duration_min)}</div>
          {delayNote(out) && <div className="muted small">{delayNote(out)}</div>}
        </div>
        <div>
          <div className="muted small">To {from}</div>
          <div className={`big ${inn?.delay_min && inn.delay_min >= 4 ? 'error' : ''}`}>{minutesLabel(inn?.duration_min)}</div>
          {delayNote(inn) && <div className="muted small">{delayNote(inn)}</div>}
        </div>
      </div>
      <div className="muted small" style={{ marginTop: 12 }}>
        {[via, miles != null ? `${miles} mi` : '', traffic].filter(Boolean).join(' · ')}
      </div>
      {view.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
    </div>
  )
}

export default function CommutePage({ hosts }: ModulePageProps) {
  return (
    <div className="page">
      <header className="page-header">
        <h1>Commute</h1>
        <p className="muted">Shown on Overview</p>
      </header>
      <CommuteCard hosts={hosts} />
      {!pickCommute(hosts) && (
        <div className="card empty">Enable the commute module on any host to show Home → JSC on Overview.</div>
      )}
    </div>
  )
}
