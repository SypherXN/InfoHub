import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type UsageWindow = {
  name: string
  used_percent?: number | null
  state?: string
  resets_at?: string | null
  balance_usd?: number
}

type Provider = {
  id: string
  label: string
  authenticated?: boolean
  availability?: string | null
  plan?: string | null
  error?: string | null
  windows?: UsageWindow[]
}

type AiUsageData = { providers?: Provider[] }

const WINDOW_LABELS: Record<string, string> = {
  rolling: 'Rolling',
  weekly: 'Weekly',
  monthly: 'Monthly',
  credits_balance: 'Credits',
  primary_5h: '5 hour',
  secondary_7d: '7 day',
  '5h': '5 hour',
  '7d': '7 day',
  auto: 'Auto',
  api: 'API',
  gemini_weekly: 'Gemini weekly',
  gemini_5h: 'Gemini 5 hour',
  claude_gpt_weekly: 'Claude/GPT weekly',
  claude_gpt_5h: 'Claude/GPT 5 hour',
}

export function windowLabel(name: string): string {
  return WINDOW_LABELS[name] || name.replace(/_/g, ' ')
}

export function windowText(w: UsageWindow): string {
  if (typeof w.balance_usd === 'number') return `$${w.balance_usd.toFixed(2)}`
  if (typeof w.used_percent === 'number') return `${Math.round(w.used_percent)}% used`
  return 'n/a'
}

function tone(w: UsageWindow): string {
  const p = w.used_percent
  if (typeof p !== 'number') return 'ok'
  return p >= 90 ? 'bad' : p >= 70 ? 'warn' : 'ok'
}

export default function AiUsagePage({ hosts, moduleId = 'aiusage' }: ModulePageProps) {
  const views = hosts
    .map((host) => ({ host, view: host.module_data?.[moduleId] }))
    .filter((row) => row.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>AI Usage</h1>
        <p className="muted">Usage limits and credits for each AI provider in use</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          AI Usage is not reporting yet. Install <code>modules/aiusage</code> on the PC that runs OpenCode and enable it
          in Settings.
        </div>
      )}

      {views.map(({ host, view }) => {
        const providers = ((view?.data || {}) as AiUsageData).providers || []
        const badge = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${badge}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="chart-grid">
              {providers.map((p) => (
                <div key={p.id} className="card" style={{ margin: 0 }}>
                  <div className="card-title-row">
                    <strong>{p.label}</strong>
                    <span className={`badge ${p.authenticated && !p.error ? 'ok' : 'warn'}`}>
                      {p.error ? 'Error' : p.authenticated ? p.plan || p.availability || 'Signed in' : 'Signed out'}
                    </span>
                  </div>
                  {(p.windows || []).map((w) => (
                    <div key={w.name} style={{ marginTop: 8 }}>
                      <div className="card-title-row">
                        <span className="muted small">{windowLabel(w.name)}</span>
                        <span className={`badge ${tone(w)}`}>{windowText(w)}</span>
                      </div>
                      {w.resets_at && <div className="muted small">resets {new Date(w.resets_at).toLocaleString()}</div>}
                    </div>
                  ))}
                  {p.error && <p className="error small">{p.error}</p>}
                </div>
              ))}
            </div>
            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}
