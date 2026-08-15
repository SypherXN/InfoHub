import { useEffect, useMemo, useState } from 'react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from 'recharts'
import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'
import { backupPhrase, type BackupInfo } from '../backup'
import { ChartSurface, ChartSyncGroup, STATIC_CHART, SyncedCursor, SyncedTooltip, suppressChartNativeSelect, useChartScrub } from '../SyncedCharts'

export type MtaLabPosition = {
  symbol?: string
  quantity?: number | null
  avg_cost?: number | null
  last_price?: number | null
  market_value?: number | null
  cost_basis?: number | null
  unrealized_pnl?: number | null
  asset_class?: string
  option_right?: string | null
  strike?: number | null
  expiry?: string | null
  side?: string | null
  contracts?: number | null
  multiplier?: number | null
  reserved_usd?: number | null
  underlying?: string | null
}

export type MtaLabCurvePoint = {
  at?: string
  equity_usd?: number | null
  lane_return_pct?: number | null
  market_return_pct?: number | null
}

export type MtaLabLane = {
  id?: string | number
  name?: string
  lane_role?: string
  status?: string
  strategy_version?: string
  plan_version?: string
  initial_cash_usd?: number | null
  equity_usd?: number | null
  cash_usd?: number | null
  reserved_usd?: number | null
  available_cash_usd?: number | null
  equity_mv_usd?: number | null
  options_mv_usd?: number | null
  unrealized_pnl_usd?: number | null
  total_return_usd?: number | null
  total_return_pct?: number | null
  daily_return_usd?: number | null
  daily_return_pct?: number | null
  market_return_pct?: number | null
  excess_return_pct?: number | null
  daily_market_return_pct?: number | null
  daily_excess_return_pct?: number | null
  positions?: MtaLabPosition[]
  curve?: MtaLabCurvePoint[]
}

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
    live_lane_id?: string | number | null
    live_lane_name?: string | null
    total_return_pct?: number | null
    daily_return_pct?: number | null
    excess_return_pct?: number | null
  }
  market?: {
    benchmark_symbol?: string
    benchmark_name?: string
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
  lanes?: MtaLabLane[]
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
  backup?: BackupInfo
}

const ROLE_ORDER: Record<string, number> = { live: 0, shadow: 1, research: 2 }

const LANE_APPROACH: Record<string, string> = {
  primary: 'Balanced research',
  'technical-trend': 'Technical trend',
  'news-event': 'News / events',
  'ticker-explorer': 'Ticker discovery',
  'reddit-research': 'Reddit / social',
  'options-research': 'Options / mixed research',
  'odte-index': '0DTE index',
  'odte-reddit': '0DTE Reddit',
  '1dte-news': '1DTE news',
  '1dte-reddit-loose': '1DTE Reddit / loose',
}

const LANE_ACCENT = [
  '#5b8cff',
  '#3ecf8e',
  '#f0a05a',
  '#c084fc',
  '#38bdf8',
  '#ff7b7b',
  '#eab308',
  '#14b8a6',
  '#818cf8',
  '#fb7185',
]

export function laneApproachName(name?: string): string {
  if (!name) return ''
  return LANE_APPROACH[name] || ''
}

export function isOptionsStyleLane(name?: string): boolean {
  const n = (name || '').toLowerCase()
  return n === 'options-research' || n.includes('dte')
}

export function laneAccent(id?: string | number): string {
  const n = Number(id)
  if (!Number.isFinite(n) || n < 1) return LANE_ACCENT[0]
  return LANE_ACCENT[(Math.trunc(n) - 1) % LANE_ACCENT.length]
}

export function sortMtaLanes(lanes: MtaLabLane[]): MtaLabLane[] {
  return [...lanes].sort((a, b) => {
    const role = (ROLE_ORDER[a.lane_role || ''] ?? 9) - (ROLE_ORDER[b.lane_role || ''] ?? 9)
    if (role !== 0) return role
    return Number(a.id || 0) - Number(b.id || 0)
  })
}

function laneKey(hostId: string, lane: MtaLabLane): string {
  return `${hostId}:${lane.id ?? lane.name ?? 'lane'}`
}

export default function MtaLabPage({ hosts, moduleId = 'mtalab' }: ModulePageProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  const selected = useMemo(() => {
    if (!selectedKey) return null
    for (const { host, view } of views) {
      const data = (view?.data || {}) as MtaLabData
      const lane = sortMtaLanes(data.lanes || []).find((item) => laneKey(host.id, item) === selectedKey)
      if (lane) return { host, view, data, lane }
    }
    return null
  }, [selectedKey, views])

  useEffect(() => {
    if (selectedKey && !selected) setSelectedKey(null)
  }, [selectedKey, selected])

  if (selected) {
    return (
      <LaneDetail
        hostname={selected.host.hostname}
        observedAt={selected.view?.observed_at || ''}
        stale={!!selected.view?.stale}
        lane={selected.lane}
        benchmark={selected.data.market?.benchmark_symbol || 'SPY'}
        benchmarkName={selected.data.market?.benchmark_name || 'S&P 500 (SPY)'}
        onBack={() => setSelectedKey(null)}
      />
    )
  }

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
        const backup = backupPhrase(data.backup)
        const benchmark = data.market?.benchmark_name || data.market?.benchmark_symbol || 'S&P 500 (SPY)'
        const lanes = sortMtaLanes(data.lanes || [])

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
              <Stat label="Live equity" value={fmtUsd(mobile?.total_equity_usd)} />
              <Stat label="Total return" value={fmtPct(mobile?.total_return_pct)} tone={returnTone(mobile?.total_return_pct)} />
              <Stat label="Daily return" value={fmtPct(mobile?.daily_return_pct)} tone={returnTone(mobile?.daily_return_pct)} />
              <Stat label={`vs ${data.market?.benchmark_symbol || 'SPY'}`} value={fmtPct(mobile?.excess_return_pct)} tone={returnTone(mobile?.excess_return_pct)} />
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
              <Stat label="Backup" value={backup?.short ?? '—'} ok={backup?.ok !== false} />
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

            {lanes.length > 0 && (
              <section className="mta-lanes" style={{ marginTop: 16 }}>
                <div className="card-title-row">
                  <strong>Lanes</strong>
                  <span className="muted small">{lanes.length} · vs buy-and-hold {benchmark}</span>
                </div>
                <p className="muted small" style={{ margin: '0 0 10px' }}>
                  Total, Daily, and vs SPY match the MTA Lab report: first snapshot to last run.
                  Daily is the last run versus the last print before UTC midnight. Current book
                  and holdings still use live quotes. Option marks are included in lane equity.
                  Starting cash can differ (options and DTE lanes start at $5k) — compare % and vs SPY, not dollar P&amp;L.
                </p>
                <div className="mta-compare-wrap no-swipe">
                  <table className="mta-compare">
                    <thead>
                      <tr>
                        <th>Lane</th>
                        <th>Start</th>
                        <th>Equity</th>
                        <th>Total</th>
                        <th>Daily</th>
                        <th>vs {data.market?.benchmark_symbol || 'SPY'}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lanes.map((lane) => {
                        const title = String(lane.name || lane.id || 'Lane')
                        const approach = laneApproachName(lane.name)
                        const live = lane.lane_role === 'live'
                        return (
                          <tr key={String(lane.id || lane.name)} className={live ? 'live' : undefined}>
                            <td>
                              <button
                                type="button"
                                className="mta-compare-open"
                                onClick={() => setSelectedKey(laneKey(host.id, lane))}
                              >
                                <span className="mta-lane-swatch" style={{ background: laneAccent(lane.id) }} />
                                <span>
                                  <strong>{approach || title}</strong>
                                  <span className="muted small">
                                    {approach && approach !== title ? ` · ${title}` : ''}
                                    {lane.lane_role ? ` · ${lane.lane_role}` : ''}
                                    {lane.status && lane.status !== 'active' ? ` · ${lane.status}` : ''}
                                  </span>
                                </span>
                              </button>
                            </td>
                            <td>{fmtUsd(lane.initial_cash_usd)}</td>
                            <td>{fmtUsd(lane.equity_usd)}</td>
                            <td className={toneClass(returnTone(lane.total_return_pct))}>{fmtPct(lane.total_return_pct)}</td>
                            <td className={toneClass(returnTone(lane.daily_return_pct))}>{fmtPct(lane.daily_return_pct)}</td>
                            <td className={toneClass(returnTone(lane.excess_return_pct))}>{fmtPct(lane.excess_return_pct)}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
                <div className="mta-lane-grid">
                  {lanes.map((lane) => (
                    <LaneCard
                      key={String(lane.id || lane.name)}
                      lane={lane}
                      benchmark={data.market?.benchmark_symbol || 'SPY'}
                      onOpen={() => setSelectedKey(laneKey(host.id, lane))}
                    />
                  ))}
                </div>
              </section>
            )}

            <div className="chart-grid" style={{ marginTop: 16 }}>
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

function LaneCard({
  lane,
  benchmark,
  onOpen,
}: {
  lane: MtaLabLane
  benchmark: string
  onOpen: () => void
}) {
  const live = lane.lane_role === 'live'
  const title = String(lane.name || lane.id || 'Lane')
  const approach = laneApproachName(lane.name)
  const held = (lane.positions || []).length
  const optionCount = (lane.positions || []).filter((p) => p.asset_class === 'option').length
  let holdLabel = 'Cash only'
  if (held > 0) {
    holdLabel = `${held} holding${held === 1 ? '' : 's'}`
    if (optionCount > 0) holdLabel += ` · ${optionCount} option${optionCount === 1 ? '' : 's'}`
  }
  return (
    <button
      type="button"
      className={`card mta-lane-card ${live ? 'live' : ''}`}
      style={{ margin: 0, borderLeftColor: laneAccent(lane.id) }}
      aria-label={`Open ${title}`}
      onClick={onOpen}
    >
      <div className="card-title-row">
        <strong>{title}</strong>
        <span className="mta-lane-badges">
          {lane.lane_role ? <span className={`badge ${live ? 'ok' : ''}`}>{lane.lane_role}</span> : null}
          {lane.status && lane.status !== 'active' ? <span className="badge warn">{lane.status}</span> : null}
        </span>
      </div>
      {approach ? <div className="muted small">{approach}</div> : null}
      <div className="muted small">
        {lane.plan_version ? `plan ${lane.plan_version}` : lane.strategy_version || ''}
        {lane.initial_cash_usd != null ? ` · start ${fmtUsd(lane.initial_cash_usd)}` : ''}
      </div>
      <div className="mta-lane-equity">{fmtUsd(lane.equity_usd)}</div>
      <div className="mta-lane-metrics">
        <ReturnStat label="Total" usd={lane.total_return_usd} pct={lane.total_return_pct} />
        <ReturnStat label="Daily" usd={lane.daily_return_usd} pct={lane.daily_return_pct} />
        <ReturnStat
          label={`vs ${benchmark}`}
          pct={lane.excess_return_pct}
          detail={fmtPct(lane.market_return_pct) === '—' ? undefined : `${benchmark} ${fmtPct(lane.market_return_pct)}`}
        />
      </div>
      <div className="muted small" style={{ marginTop: 10 }}>
        {holdLabel} · tap for detail
      </div>
    </button>
  )
}

function LaneDetail({
  hostname,
  observedAt,
  stale,
  lane,
  benchmark,
  benchmarkName,
  onBack,
}: {
  hostname: string
  observedAt: string
  stale: boolean
  lane: MtaLabLane
  benchmark: string
  benchmarkName: string
  onBack: () => void
}) {
  const live = lane.lane_role === 'live'
  const approach = laneApproachName(lane.name)
  const positions = [...(lane.positions || [])]
  const reserved = lane.reserved_usd || 0
  const optionsMv = lane.options_mv_usd
  const emptyHoldings = isOptionsStyleLane(lane.name)
    ? 'No simulated positions yet. Equity shares and option lots appear here after paper fills.'
    : 'No simulated positions yet.'
  const curve = (lane.curve || []).map((p) => {
    const ts = p.at ? Date.parse(p.at) : NaN
    return {
      ...p,
      t: chartTick(p.at),
      ts: Number.isFinite(ts) ? ts : undefined,
      equity: p.equity_usd,
      lanePct: p.lane_return_pct,
      marketPct: p.market_return_pct,
    }
  })
  return (
    <div className="page">
      <header className="page-header">
        <div className="btn-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn" onClick={onBack} aria-label="Back to MTA Lab">
            ← MTA Lab
          </button>
        </div>
        <div className="card-title-row" style={{ marginTop: 12, marginBottom: 0 }}>
          <h1 style={{ margin: 0 }}>{lane.name || lane.id || 'Lane'}</h1>
          <span className="mta-lane-badges">
            {lane.lane_role ? <span className={`badge ${live ? 'ok' : ''}`}>{lane.lane_role}</span> : null}
            {lane.status && lane.status !== 'active' ? <span className="badge warn">{lane.status}</span> : null}
          </span>
        </div>
        <p className="muted">
          {hostname}
          {approach ? ` · ${approach}` : ''}
          {lane.strategy_version ? ` · ${lane.strategy_version}` : ''}
          {lane.plan_version ? ` · plan ${lane.plan_version}` : ''}
          {observedAt ? ` · ${timeAgo(observedAt)}` : ''}
          {stale ? ' · stale' : ''}
        </p>
      </header>

      <div className={`card ${stale ? 'stale' : ''}`}>
        <div className="stat-row" style={{ marginTop: 0 }}>
          <Stat label="Equity" value={fmtUsd(lane.equity_usd)} />
          <Stat label="Cash" value={fmtUsd(lane.cash_usd)} />
          {reserved > 0 ? <Stat label="Reserved" value={fmtUsd(reserved)} /> : null}
          {reserved > 0 ? <Stat label="Available" value={fmtUsd(lane.available_cash_usd)} /> : null}
          <Stat label="Unrealized" value={fmtUsdSigned(lane.unrealized_pnl_usd)} tone={returnTone(lane.unrealized_pnl_usd)} />
          <Stat label="Total" value={fmtPct(lane.total_return_pct)} tone={returnTone(lane.total_return_pct)} />
          <Stat label="Daily" value={fmtPct(lane.daily_return_pct)} tone={returnTone(lane.daily_return_pct)} />
          <Stat label={`vs ${benchmark}`} value={fmtPct(lane.excess_return_pct)} tone={returnTone(lane.excess_return_pct)} />
        </div>
        {(lane.equity_mv_usd != null || optionsMv != null) && (lane.equity_mv_usd || optionsMv) ? (
          <div className="muted small mta-book-mix">
            <span>Equity MV {fmtUsd(lane.equity_mv_usd)}</span>
            <span>Options MV {fmtUsd(optionsMv)}</span>
            {reserved > 0 ? <span>CSP collateral {fmtUsd(reserved)}</span> : null}
          </div>
        ) : null}
      </div>

      <ChartSyncGroup id={`mta-${String(lane.id || lane.name || 'lane')}`} className="mta-chart-sync">
        <LaneEquityCharts curve={curve} benchmark={benchmark} benchmarkName={benchmarkName} />
      </ChartSyncGroup>

      <div className="card">
        <div className="card-title-row">
          <strong>Holdings</strong>
          <span className="muted small">{positions.length ? `${positions.length}` : 'none'}</span>
        </div>
        {positions.length === 0 ? (
          <p className="muted" style={{ marginBottom: 0 }}>{emptyHoldings}</p>
        ) : (
          <ul className="plain-list mta-holdings">
            {positions.map((pos, i) => (
              <li key={`${pos.symbol || 'pos'}-${i}`}>
                <div className="card-title-row" style={{ marginBottom: 0 }}>
                  <strong>{pos.symbol || '—'}</strong>
                  <span className={`stat-value ${toneClass(returnTone(pos.unrealized_pnl))}`}>
                    {fmtUsdSigned(pos.unrealized_pnl)}
                  </span>
                </div>
                <div className="muted small">{holdingDetail(pos)}</div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

function ReturnStat({
  label,
  usd,
  pct,
  detail,
}: {
  label: string
  usd?: number | null
  pct?: number | null
  detail?: string
}) {
  const tone = returnTone(pct ?? usd)
  return (
    <div className="mta-return">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${toneClass(tone)}`}>{usd != null ? fmtUsdSigned(usd) : fmtPct(pct)}</div>
      {usd != null ? <div className={`muted small ${toneClass(tone)}`}>{fmtPct(pct)}</div> : null}
      {detail ? <div className="muted small">{detail}</div> : null}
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

function Stat({
  label,
  value,
  ok,
  tone,
}: {
  label: string
  value: string
  ok?: boolean
  tone?: 'up' | 'down' | 'flat'
}) {
  const cls = tone ? toneClass(tone) : ok === false ? 'error' : ''
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${cls}`}>{value}</div>
    </div>
  )
}

export function fmtUsd(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  return n.toLocaleString(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 2 })
}

export function fmtUsdSigned(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  const abs = Math.abs(n).toLocaleString(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 2 })
  if (n > 0) return `+${abs}`
  if (n < 0) return `-${abs}`
  return abs
}

export function fmtPct(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  const sign = n > 0 ? '+' : ''
  return `${sign}${n.toFixed(2)}%`
}

export function returnTone(n?: number | null): 'up' | 'down' | 'flat' {
  if (n == null || Number.isNaN(n) || n === 0) return 'flat'
  return n > 0 ? 'up' : 'down'
}

function toneClass(tone?: 'up' | 'down' | 'flat'): string {
  if (tone === 'up') return 'up'
  if (tone === 'down') return 'down'
  return ''
}

function chartTick(at?: string | number): string {
  if (at == null || at === '') return ''
  const d = new Date(at)
  if (Number.isNaN(d.getTime())) return typeof at === 'string' ? at.slice(0, 10) : ''
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

type LaneChartRow = {
  at?: string
  t: string
  ts?: number
  equity?: number | null
  lanePct?: number | null
  marketPct?: number | null
}

function LaneEquityCharts({
  curve,
  benchmark,
  benchmarkName,
}: {
  curve: LaneChartRow[]
  benchmark: string
  benchmarkName: string
}) {
  const { xDomain, defaultIndex } = useChartScrub(curve)
  const useTs = curve.length > 0 && curve.every((p) => typeof p.ts === 'number')
  const timeAxis = () => (
    <XAxis
      dataKey={useTs ? 'ts' : 't'}
      type={useTs ? 'number' : 'category'}
      domain={useTs ? (xDomain ?? ['dataMin', 'dataMax']) : undefined}
      stroke="#8b93a7"
      minTickGap={40}
      tick={{ fontSize: 11 }}
      tickFormatter={useTs ? (v) => chartTick(v) : undefined}
    />
  )
  return (
    <>
      <div className="card chart-card no-swipe" onMouseDown={suppressChartNativeSelect}>
        <div className="card-title-row"><strong>Equity curve</strong></div>
        {curve.length < 2 ? (
          <p className="muted" style={{ marginBottom: 0 }}>Need at least two snapshots to chart equity.</p>
        ) : (
          <ChartSurface>
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={curve} {...STATIC_CHART}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                {timeAxis()}
                <YAxis width={56} stroke="#8b93a7" domain={['auto', 'auto']} tickFormatter={(v) => compactUsd(Number(v))} />
                <SyncedCursor />
                <SyncedTooltip
                  defaultIndex={defaultIndex}
                  formatter={(value) => [fmtUsd(typeof value === 'number' ? value : Number(value)), 'Equity']}
                  labelFormatter={(_, payload) => String(payload?.[0]?.payload?.at || '')}
                />
                <Line type="monotone" dataKey="equity" stroke="#5b8cff" strokeWidth={2} dot={false} activeDot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </ChartSurface>
        )}
      </div>

      <div className="card chart-card no-swipe" onMouseDown={suppressChartNativeSelect}>
        <div className="card-title-row">
          <strong>vs {benchmarkName}</strong>
        </div>
        <p className="muted small" style={{ margin: '0 0 8px' }}>
          Percent return from this lane&apos;s first snapshot to its last run. {benchmark} is buy-and-hold over the same dates.
        </p>
        {curve.length < 2 ? (
          <p className="muted" style={{ marginBottom: 0 }}>Need at least two snapshots to chart vs the market.</p>
        ) : (
          <ChartSurface>
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={curve} {...STATIC_CHART}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                {timeAxis()}
                <YAxis width={48} stroke="#8b93a7" domain={['auto', 'auto']} tickFormatter={(v) => `${Number(v).toFixed(0)}%`} />
                <SyncedCursor />
                <SyncedTooltip
                  defaultIndex={defaultIndex}
                  formatter={(value, name) => [
                    fmtPct(typeof value === 'number' ? value : Number(value)),
                    name === 'marketPct' ? benchmark : 'Lane',
                  ]}
                  labelFormatter={(_, payload) => String(payload?.[0]?.payload?.at || '')}
                />
                <Legend />
                <Line type="monotone" dataKey="lanePct" name="Lane" stroke="#5b8cff" strokeWidth={2} dot={false} activeDot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="marketPct" name={benchmark} stroke="#ffb446" strokeWidth={2} dot={false} activeDot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </ChartSurface>
        )}
      </div>
    </>
  )
}

function compactUsd(n: number): string {
  if (!Number.isFinite(n)) return ''
  if (Math.abs(n) >= 1000) return `$${(n / 1000).toFixed(1)}k`
  return `$${n.toFixed(0)}`
}

function fmtQty(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  return n.toLocaleString(undefined, { maximumFractionDigits: 4 })
}

function holdingDetail(pos: MtaLabPosition): string {
  if (pos.asset_class === 'option') {
    const contracts = pos.contracts ?? Math.abs(pos.quantity || 0)
    const signed = pos.side === 'short' ? `−${fmtQty(contracts)}` : fmtQty(contracts)
    return `${positionTypeLabel(pos)} · ${pos.side || 'long'} · ${signed} ct · avg ${fmtUsd(pos.avg_cost)} prem · last ${fmtUsd(pos.last_price)} prem · ${fmtUsd(pos.market_value)}`
  }
  return `${fmtQty(pos.quantity)} sh · avg ${fmtUsd(pos.avg_cost)} · last ${fmtUsd(pos.last_price)} · ${fmtUsd(pos.market_value)}`
}

function positionTypeLabel(pos: MtaLabPosition): string {
  if (pos.asset_class !== 'option') return 'Equity'
  const right = String(pos.option_right || '').toLowerCase()
  if (right === 'c' || right === 'call') return 'Call'
  if (right === 'p' || right === 'put') return 'Put'
  return 'Option'
}
