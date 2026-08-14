import { useEffect, useState } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { client, type HistorySample, type HostSummary, type ModuleDataView } from '../api'
import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type ProblemBucket = {
  times?: string
  duration?: string
  count?: number
}

type SeriesPoint = { t?: string; v?: number }

type UpsEvent = {
  id?: number | null
  at?: string
  text?: string
  tone?: string
  duration_seconds?: number
}

type CyberPowerData = {
  source?: string
  fetched_at?: string
  host?: string
  hid?: boolean
  ident?: {
    model?: string
    firmware?: string
    rated_va?: number | null
    rated_watts?: number | null
    power_rating?: string | null
  } | null
  status?: {
    output?: string
    battery?: string
    input?: string
    on_line?: boolean
    on_battery?: boolean
    event?: string | null
    power_source_label?: string | null
    input_condition?: string | null
    output_condition?: string | null
    battery_detail?: string | null
    hardware?: string | null
  } | null
  battery?: {
    capacity_percent?: number | null
    voltage?: number | null
    temperature_c?: number | null
    runtime_seconds?: number | null
    runtime_minutes?: number | null
    replace_recommended?: boolean | null
  } | null
  input?: { voltage?: number | null; frequency_hz?: number | null; status?: string } | null
  output?: {
    voltage?: number | null
    frequency_hz?: number | null
    load_percent?: number | null
    current_amps?: number | null
    watts?: number | null
    status?: string
    rated_va?: number | null
    rated_watts?: number | null
    apparent_va?: number | null
  } | null
  problems?: {
    period_days?: number
    power_outage?: ProblemBucket
    under_voltage?: ProblemBucket
    over_voltage?: ProblemBucket
    invert?: ProblemBucket
    boost?: ProblemBucket
    buck?: ProblemBucket
    regulation?: ProblemBucket
  } | null
  events?: UpsEvent[]
  series?: {
    battery_percent?: SeriesPoint[]
    output_voltage?: SeriesPoint[]
    runtime_minutes?: SeriesPoint[]
  } | null
}

const POWER_PROBLEM_ROWS = [
  { key: 'power_outage', label: 'Power outage' },
  { key: 'under_voltage', label: 'Under Voltage' },
  { key: 'over_voltage', label: 'Over Voltage' },
  { key: 'invert', label: 'Invert total' },
] as const

const REGULATION_ROWS = [
  { key: 'boost', label: 'Boost' },
  { key: 'buck', label: 'Buck' },
  { key: 'regulation', label: 'Regular total' },
] as const

const HISTORY_HOURS = 168

function sourceLabel(data: CyberPowerData): string {
  if (data.hid) return 'USB HID'
  if (data.source === 'powerpanel') return 'PowerPanel USB'
  if (data.host) return String(data.host)
  return 'UPS'
}

function loadLine(output: CyberPowerData['output']): string {
  if (!output) return '—'
  const pct = output.load_percent != null ? `${Number(output.load_percent).toFixed(0)}%` : null
  const watts = output.watts != null ? `${Number(output.watts).toFixed(0)} W` : null
  if (pct && watts) return `${pct} (${watts})`
  return pct || watts || '—'
}

function powerRating(ident: CyberPowerData['ident']): string | null {
  if (ident?.power_rating) return ident.power_rating
  if (ident?.rated_va != null && ident?.rated_watts != null) {
    return `${Number(ident.rated_va).toFixed(0)} VA / ${Number(ident.rated_watts).toFixed(0)} Watts`
  }
  if (ident?.rated_va != null) return `${Number(ident.rated_va).toFixed(0)} VA`
  return null
}

function localSeries(points?: SeriesPoint[]): { t: string; v: number }[] {
  return (points || [])
    .filter((p) => p.t && typeof p.v === 'number' && Number.isFinite(p.v))
    .map((p) => ({ t: String(p.t), v: Number(p.v) }))
}

function chartPoints(api: HistorySample[], local?: SeriesPoint[]): { data: { t: string; v: number }[]; window: string } {
  if (api.length >= 2) {
    return {
      data: downsample(api, 96).map((s) => ({
        t: new Date(s.observed_at).toLocaleString([], {
          month: 'numeric',
          day: 'numeric',
          hour: 'numeric',
          minute: '2-digit',
        }),
        v: Number(s.value.toFixed(1)),
      })),
      window: '7d',
    }
  }
  const data = localSeries(local)
  return { data, window: data.length ? '24h' : '7d' }
}

async function loadMetric(hostId: string, metric: string): Promise<HistorySample[]> {
  try {
    const res = await client.history(hostId, metric, HISTORY_HOURS)
    return res.samples || []
  } catch {
    return []
  }
}

export default function CyberPowerPage({ hosts, moduleId = 'cyberpower' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>CyberPower UPS</h1>
        <p className="muted">USB via PowerPanel on the PC attached to the UPS</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          UPS module not reporting yet. Install it on the PC with the USB cable, keep PowerPanel Personal
          running, then enable the module in Settings.
        </div>
      )}

      {views.map(({ host, view }) => (
        <HostUpsPanel key={host.id} host={host} view={view!} />
      ))}
    </div>
  )
}

function HostUpsPanel({ host, view }: { host: HostSummary; view: ModuleDataView }) {
  const data = (view.data || {}) as CyberPowerData
  const [batteryHist, setBatteryHist] = useState<HistorySample[]>([])
  const [loadHist, setLoadHist] = useState<HistorySample[]>([])
  const [wattsHist, setWattsHist] = useState<HistorySample[]>([])
  const [voltHist, setVoltHist] = useState<HistorySample[]>([])
  const [runtimeHist, setRuntimeHist] = useState<HistorySample[]>([])

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      const [battery, load, watts, volt, runtime] = await Promise.all([
        loadMetric(host.id, 'cyberpower.battery_percent'),
        loadMetric(host.id, 'cyberpower.load_percent'),
        loadMetric(host.id, 'cyberpower.watts'),
        loadMetric(host.id, 'cyberpower.output_voltage'),
        loadMetric(host.id, 'cyberpower.runtime_minutes'),
      ])
      if (!cancelled) {
        setBatteryHist(battery)
        setLoadHist(load)
        setWattsHist(watts)
        setVoltHist(volt)
        setRuntimeHist(runtime)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [host.id])

  const status = data.status
  const battery = data.battery
  const output = data.output
  const input = data.input
  const onBattery = !!status?.on_battery
  const tone = view.quality === 'ok' && !view.stale ? 'ok' : 'warn'
  const rating = powerRating(data.ident)
  const batteryChart = chartPoints(batteryHist, data.series?.battery_percent)
  const voltChart = chartPoints(voltHist, data.series?.output_voltage)
  const loadChart = chartPoints(loadHist)
  const wattsChart = chartPoints(wattsHist)
  const runtimeChart = chartPoints(runtimeHist, data.series?.runtime_minutes)

  return (
    <>
      <div className={`card ${view.stale ? 'stale' : ''}`}>
        <div className="card-title-row">
          <strong>{host.hostname}</strong>
          <span className={`badge ${onBattery ? 'warn' : tone}`}>
            {onBattery ? 'On battery' : status?.on_line ? 'On line' : status?.output || view.quality || 'unknown'}
            {' · '}
            {timeAgo(view.observed_at || '')}
          </span>
        </div>
        <div className="muted small">
          {sourceLabel(data)} · {data.ident?.model || 'CyberPower'}
          {rating ? ` · ${rating}` : ''}
        </div>

        <div className="stat-row" style={{ marginTop: 16 }}>
          <Stat
            label="Power source"
            value={status?.power_source_label || (onBattery ? 'Battery Power' : 'AC Utility')}
          />
          <Stat
            label="Battery"
            value={battery?.capacity_percent != null ? `${Number(battery.capacity_percent).toFixed(0)}%` : '—'}
            ok={(battery?.capacity_percent ?? 100) > 20}
          />
          <Stat
            label="Runtime"
            value={battery?.runtime_minutes != null ? `${Number(battery.runtime_minutes).toFixed(0)} min.` : '—'}
          />
        </div>

        <div className="stat-row">
          <Stat
            label="Load"
            value={output?.load_percent != null ? `${Number(output.load_percent).toFixed(0)}%` : '—'}
          />
          <Stat
            label="Watts"
            value={output?.watts != null ? `${Number(output.watts).toFixed(0)}` : '—'}
          />
          <Stat
            label="Output"
            value={output?.voltage != null ? `${Number(output.voltage).toFixed(0)} V` : '—'}
          />
        </div>

        <dl className="status-list">
          <dt>Input condition</dt>
          <dd>{status?.input_condition || input?.status || '—'}</dd>
          <dt>Output condition</dt>
          <dd>{status?.output_condition || output?.status || '—'}</dd>
          <dt>Battery status</dt>
          <dd>{status?.battery_detail || '—'}</dd>
          <dt>UPS load</dt>
          <dd>{loadLine(output)}</dd>
          <dt>Hardware</dt>
          <dd>{status?.hardware || '—'}</dd>
          {battery?.voltage != null && (
            <>
              <dt>Battery voltage</dt>
              <dd>{`${Number(battery.voltage).toFixed(1)} V`}</dd>
            </>
          )}
        </dl>

        {battery?.replace_recommended ? (
          <p className="error" style={{ marginTop: 12 }}>Battery replacement recommended</p>
        ) : null}

        {view.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
      </div>

      <div className="chart-grid">
        <ChartCard title={`Battery % (${batteryChart.window})`} data={batteryChart.data} color="#3ecf8e" domain={[0, 100]} />
        <ChartCard title={`Output V (${voltChart.window})`} data={voltChart.data} color="#5b8cff" domain={['auto', 'auto']} />
        <ChartCard title={`Load % (${loadChart.window})`} data={loadChart.data} color="#f0a05a" domain={[0, 100]} />
        <ChartCard title={`Watts (${wattsChart.window})`} data={wattsChart.data} color="#c084fc" domain={['auto', 'auto']} />
        <ChartCard title={`Runtime min (${runtimeChart.window})`} data={runtimeChart.data} color="#ff7b7b" domain={['auto', 'auto']} />
      </div>

      <div className="card">
        <div className="card-title-row"><strong>Hardware Information</strong></div>
        <dl className="status-list">
          <dt>Model Name</dt>
          <dd>{data.ident?.model || '—'}</dd>
          <dt>Firmware Version</dt>
          <dd>{data.ident?.firmware || '—'}</dd>
          <dt>Power Rating</dt>
          <dd>{rating || '—'}</dd>
        </dl>
      </div>

      {data.problems && (
        <div className="card">
          <div className="card-title-row">
            <strong>Power Problem Summary</strong>
            <span className="muted small">Last {data.problems.period_days === 7 ? 'week' : `${data.problems.period_days || 7}d`}</span>
          </div>
          <div className="ups-summary-grid">
            <ProblemTable title="Power problems" rows={POWER_PROBLEM_ROWS} problems={data.problems} />
            <ProblemTable title="Voltage regulation" rows={REGULATION_ROWS} problems={data.problems} />
          </div>
        </div>
      )}

      {data.events && (
        <div className="card">
          <div className="card-title-row"><strong>Event Logs</strong></div>
          {data.events.length === 0 ? (
            <p className="muted">No events in PowerPanel log</p>
          ) : (
            <ul className="event-log">
              {data.events.map((ev, i) => (
                <li key={`${ev.at}-${ev.id}-${i}`} className="event-log-row">
                  <span className={`event-dot ${ev.tone || 'info'}`} />
                  <div>
                    <div className="muted small">{ev.at || '—'}</div>
                    <div>{ev.text || 'UPS event'}</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  )
}

function ProblemTable({
  title,
  rows,
  problems,
}: {
  title: string
  rows: readonly { key: keyof NonNullable<CyberPowerData['problems']>; label: string }[]
  problems: NonNullable<CyberPowerData['problems']>
}) {
  return (
    <div>
      <div className="muted small">{title}</div>
      <table className="ups-table">
        <thead>
          <tr>
            <th></th>
            <th>Number of times</th>
            <th>Amount of time</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const bucket = problems[row.key] as ProblemBucket | undefined
            return (
              <tr key={row.key}>
                <td>{row.label}</td>
                <td>{bucket?.times || 'Never'}</td>
                <td>{bucket?.duration || 'None'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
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
        {data.length < 2 ? (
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

function downsample(samples: HistorySample[], max: number) {
  if (samples.length <= max) return samples
  const step = Math.ceil(samples.length / max)
  return samples.filter((_, i) => i % step === 0)
}
