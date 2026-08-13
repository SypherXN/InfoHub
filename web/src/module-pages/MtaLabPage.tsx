import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type MtaLabData = {
  source?: string
  database_path?: string
  fetched_at?: string
  enrichment?: string
  health?: { status?: string; service?: string; database?: string }
  auth_status?: { dashboard_login_required?: boolean; read_key_required?: boolean }
  mobile?: {
    strategy_mode?: string
    trading_enabled?: boolean
    kill_switch?: boolean
    total_equity_usd?: number
    open_alerts?: number
    last_run_at?: string
    last_run_status?: string
    preflight_ready?: boolean
    budget_ok?: boolean
    live_lane_id?: string | null
    live_lane_name?: string | null
  }
  stats?: {
    total_runs?: number
    completed_runs?: number
    failed_runs?: number
    total_decisions?: number
    simulated_trades?: number
    live_trades?: number
    holds_and_skips?: number
    total_cursor_cost_usd?: number
  }
  lanes?: Array<{
    id?: string
    name?: string
    lane_role?: string
    status?: string
    strategy_version?: string
    initial_cash_usd?: number
  }>
  freshness?: {
    ready_for_analysis?: boolean
    stale_sources?: string[]
    missing_sources?: string[]
    warnings?: string[]
  }
  alerts?: { count?: number; titles?: string[] }
  intervention?: {
    intervention_required?: boolean
    recommended_action?: string
    triggers?: string[]
  }
}

export default function MtaLabPage({ hosts, moduleId = 'mtalab' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>MTA Lab</h1>
        <p className="muted">Trading lab status from the co-located MTA-Lab SQLite database</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          MTA Lab module not reporting yet. Install it on the MTA-Lab host, point
          <code> database_path </code> / <code>MTA_DATABASE_PATH</code> at
          <code> mta_lab.db</code>, and enable the module in Settings.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as MtaLabData
        const health = data.health
        const mobile = data.mobile
        const stats = data.stats
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        const apiOk = health?.status === 'ok'
        const kill = !!mobile?.kill_switch
        const trading = !!mobile?.trading_enabled

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">
              {data.source || 'sqlite'} · {data.database_path || 'unknown db'}
              {health?.service ? ` · ${health.service}` : ''}
            </div>

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="API" value={health?.status || '—'} ok={apiOk} />
              <Stat label="DB" value={health?.database || '—'} ok={health?.database === 'ok'} />
              <Stat label="Mode" value={mobile?.strategy_mode || '—'} />
              <Stat label="Trading" value={trading ? 'On' : 'Off'} ok={!kill} />
            </div>

            <div className="stat-row">
              <Stat label="Kill switch" value={kill ? 'Armed' : 'Clear'} ok={!kill} />
              <Stat label="Equity" value={fmtUsd(mobile?.total_equity_usd)} />
              <Stat
                label="Alerts"
                value={String(mobile?.open_alerts ?? data.alerts?.count ?? '—')}
                ok={(mobile?.open_alerts ?? data.alerts?.count ?? 0) === 0}
              />
              <Stat
                label="Preflight"
                value={mobile?.preflight_ready ? 'Ready' : 'Not ready'}
                ok={!!mobile?.preflight_ready}
              />
            </div>

            <div className="summary-strip" style={{ marginTop: 16 }}>
              <div>
                <div className="muted small">Live lane</div>
                <div className="big">{mobile?.live_lane_name || mobile?.live_lane_id || '—'}</div>
              </div>
              <div>
                <div className="muted small">Last run</div>
                <div>
                  {mobile?.last_run_status || '—'}
                  {mobile?.last_run_at ? (
                    <span className="muted small"> · {timeAgo(mobile.last_run_at)}</span>
                  ) : null}
                </div>
              </div>
              <div>
                <div className="muted small">Budget</div>
                <div className="big">{mobile?.budget_ok === false ? 'Over' : mobile?.budget_ok ? 'OK' : '—'}</div>
              </div>
              <div>
                <div className="muted small">Freshness</div>
                <div className="big">
                  {data.freshness?.ready_for_analysis === true
                    ? 'Ready'
                    : data.freshness?.ready_for_analysis === false
                      ? 'Stale'
                      : '—'}
                </div>
              </div>
            </div>

            {stats && (
              <div className="stat-row" style={{ marginTop: 16 }}>
                <Stat label="Runs" value={`${stats.completed_runs ?? 0}/${stats.total_runs ?? 0}`} />
                <Stat label="Failed" value={String(stats.failed_runs ?? 0)} ok={(stats.failed_runs ?? 0) === 0} />
                <Stat label="Sim / live" value={`${stats.simulated_trades ?? 0} / ${stats.live_trades ?? 0}`} />
                <Stat label="Cursor $" value={fmtUsd(stats.total_cursor_cost_usd)} />
              </div>
            )}

            <div className="chart-grid" style={{ marginTop: 16 }}>
              {(data.lanes || []).length > 0 && (
                <div className="card" style={{ margin: 0 }}>
                  <div className="card-title-row"><strong>Lanes</strong></div>
                  <ul className="plain-list">
                    {(data.lanes || []).map((lane) => (
                      <li key={lane.id || lane.name}>
                        <strong>{lane.name || lane.id}</strong>
                        <span className="muted small">
                          {' '}
                          · {lane.lane_role || 'lane'} · {lane.status || '—'}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <ListCard title="Open alerts" items={data.alerts?.titles} empty="No open alerts" />

              {(data.freshness?.stale_sources?.length ||
                data.freshness?.missing_sources?.length ||
                data.freshness?.warnings?.length) ? (
                <ListCard
                  title="Freshness issues"
                  items={[
                    ...(data.freshness?.stale_sources || []).map((s) => `stale: ${s}`),
                    ...(data.freshness?.missing_sources || []).map((s) => `missing: ${s}`),
                    ...(data.freshness?.warnings || []),
                  ]}
                  empty="No freshness issues"
                />
              ) : null}

              {data.intervention && (
                <div className="card" style={{ margin: 0 }}>
                  <div className="card-title-row">
                    <strong>Intervention</strong>
                    <span className={`badge ${data.intervention.intervention_required ? 'warn' : 'ok'}`}>
                      {data.intervention.intervention_required ? 'Required' : 'Clear'}
                    </span>
                  </div>
                  <div>{data.intervention.recommended_action || '—'}</div>
                  {(data.intervention.triggers || []).length > 0 && (
                    <ul className="plain-list" style={{ marginTop: 8 }}>
                      {(data.intervention.triggers || []).map((t, i) => (
                        <li key={`${t}-${i}`}>{t}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>

            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

function ListCard({ title, items, empty }: { title: string; items?: string[]; empty: string }) {
  return (
    <div className="card" style={{ margin: 0 }}>
      <div className="card-title-row"><strong>{title}</strong></div>
      <ul className="plain-list">
        {(items || []).length === 0 && <li className="muted">{empty}</li>}
        {(items || []).map((t, i) => (
          <li key={`${t}-${i}`}>{t}</li>
        ))}
      </ul>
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

function fmtUsd(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  return n.toLocaleString(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 2 })
}
