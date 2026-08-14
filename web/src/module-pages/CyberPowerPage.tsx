import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type CyberPowerData = {
  source?: string
  fetched_at?: string
  host?: string
  hid?: boolean
  ident?: { model?: string; firmware?: string; serial?: string; rated_va?: number | null; rated_watts?: number | null } | null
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
}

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

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as CyberPowerData
        const status = data.status
        const battery = data.battery
        const output = data.output
        const input = data.input
        const onBattery = !!status?.on_battery
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        const rated =
          data.ident?.rated_va != null && data.ident?.rated_watts != null
            ? `${Number(data.ident.rated_watts).toFixed(0)} W / ${Number(data.ident.rated_va).toFixed(0)} VA`
            : data.ident?.rated_va != null
              ? `${Number(data.ident.rated_va).toFixed(0)} VA`
              : null

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${onBattery ? 'warn' : tone}`}>
                {onBattery ? 'On battery' : status?.on_line ? 'On line' : status?.output || view?.quality || 'unknown'}
                {' · '}
                {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">
              {sourceLabel(data)} · {data.ident?.model || 'CyberPower'}
              {data.ident?.firmware ? ` · fw ${data.ident.firmware}` : ''}
              {rated ? ` · ${rated}` : ''}
            </div>

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat
                label="Battery"
                value={battery?.capacity_percent != null ? `${Number(battery.capacity_percent).toFixed(0)}%` : '—'}
                ok={(battery?.capacity_percent ?? 100) > 20}
              />
              <Stat
                label="Runtime"
                value={
                  battery?.runtime_minutes != null
                    ? `${Number(battery.runtime_minutes).toFixed(0)}m`
                    : '—'
                }
              />
              <Stat
                label="Load"
                value={output?.load_percent != null ? `${Number(output.load_percent).toFixed(0)}%` : '—'}
              />
              <Stat
                label="Watts"
                value={output?.watts != null ? `${Number(output.watts).toFixed(0)}` : '—'}
              />
            </div>

            <dl className="status-list">
              <dt>Power source</dt>
              <dd>{status?.power_source_label || (onBattery ? 'Battery Power' : 'AC Utility Power')}</dd>
              <dt>Output voltage</dt>
              <dd>{output?.voltage != null ? `${Number(output.voltage).toFixed(0)} V` : '—'}</dd>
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
