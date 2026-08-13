import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type CyberPowerData = {
  source?: string
  fetched_at?: string
  host?: string
  ident?: { model?: string; firmware?: string; serial?: string } | null
  status?: {
    output?: string
    battery?: string
    input?: string
    on_line?: boolean
    on_battery?: boolean
  } | null
  battery?: {
    capacity_percent?: number | null
    voltage?: number | null
    temperature_c?: number | null
    runtime_seconds?: number | null
    runtime_minutes?: number | null
  } | null
  input?: { voltage?: number | null; frequency_hz?: number | null; status?: string } | null
  output?: {
    voltage?: number | null
    frequency_hz?: number | null
    load_percent?: number | null
    current_amps?: number | null
    watts?: number | null
    status?: string
  } | null
}

export default function CyberPowerPage({ hosts, moduleId = 'cyberpower' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>CyberPower UPS</h1>
        <p className="muted">RMCARD status polled over SNMP from a LAN host</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          UPS module not reporting yet. Install it on a host that can reach the UPS Ethernet card, set
          <code> host </code> / <code>CYBERPOWER_HOST</code>, enable SNMP on the card, then enable the module.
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
              {data.host || 'UPS'} · {data.ident?.model || 'CyberPower'}
              {data.ident?.firmware ? ` · fw ${data.ident.firmware}` : ''}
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

            <div className="summary-strip" style={{ marginTop: 16 }}>
              <div>
                <div className="muted small">Input</div>
                <div className="big">
                  {input?.voltage != null ? `${Number(input.voltage).toFixed(0)} V` : '—'}
                </div>
                <div className="muted small">{input?.status || ''}</div>
              </div>
              <div>
                <div className="muted small">Output</div>
                <div className="big">
                  {output?.voltage != null ? `${Number(output.voltage).toFixed(0)} V` : '—'}
                </div>
                <div className="muted small">{output?.status || ''}</div>
              </div>
              <div>
                <div className="muted small">Battery V</div>
                <div className="big">
                  {battery?.voltage != null ? `${Number(battery.voltage).toFixed(1)} V` : '—'}
                </div>
              </div>
              <div>
                <div className="muted small">Temp</div>
                <div className="big">
                  {battery?.temperature_c != null ? `${Number(battery.temperature_c).toFixed(0)}°C` : '—'}
                </div>
              </div>
            </div>

            {data.ident?.serial && (
              <div className="muted small" style={{ marginTop: 12 }}>
                Serial {data.ident.serial}
                {output?.current_amps != null ? ` · ${Number(output.current_amps).toFixed(1)} A` : ''}
                {input?.frequency_hz != null ? ` · ${Number(input.frequency_hz).toFixed(1)} Hz` : ''}
              </div>
            )}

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
