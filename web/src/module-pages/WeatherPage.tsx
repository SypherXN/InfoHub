import { useEffect, useState } from 'react'
import type { HostSummary, ModuleDataView } from '../api'
import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type WeatherAlert = {
  event?: string
  severity?: string
  headline?: string
}

type WeatherDay = {
  date?: string
  high?: number
  low?: number
  uv_index_max?: number
  uv_category?: string | null
  rain_chance_percent?: number | null
  rain_chance_high_percent?: number | null
  rain_chance_low_percent?: number | null
  wind_speed_min?: number | null
  wind_speed_max?: number | null
  wind_gusts_max?: number | null
  wind_direction?: string | null
  summary?: string
}

type WeatherData = {
  label?: string
  temperature_unit?: string
  wind_speed_unit?: string
  current?: {
    temperature?: number
    feels_like?: number
    humidity_percent?: number
    wind_speed?: number
    wind_gusts?: number
    wind_direction?: string | null
    uv_index?: number | null
    uv_category?: string | null
    rain_chance_percent?: number | null
    summary?: string
  }
  today?: WeatherDay
  days?: WeatherDay[]
  aqi?: {
    us_aqi?: number | null
    category?: string | null
  }
  pollen?: {
    dominant?: string | null
    grains?: number | null
    category?: string | null
  }
  alerts?: WeatherAlert[]
}

export function pickWeather(hosts: HostSummary[]): { host: HostSummary; view: ModuleDataView } | null {
  const enabled = hosts.filter((h) => (h.modules || []).some((m) => m.id === 'weather' && m.enabled))
  for (const h of enabled) {
    const view = h.module_data?.weather
    if (view) return { host: h, view }
  }
  return null
}

export function weatherDays(data: WeatherData): WeatherDay[] {
  if (Array.isArray(data.days) && data.days.length > 0) return data.days
  return data.today ? [data.today] : []
}

export function weatherDayLabel(date: string | undefined, index: number): string {
  if (index === 0) return 'Today'
  if (index === 1) return 'Tomorrow'
  if (!date) return `Day ${index + 1}`
  const parts = date.split('-').map(Number)
  if (parts.length !== 3 || parts.some((n) => Number.isNaN(n))) return `Day ${index + 1}`
  const [y, m, d] = parts
  return new Date(y, m - 1, d).toLocaleDateString('en-US', { weekday: 'short' })
}

function fmtTemp(n: number | null | undefined, unit: string): string {
  if (n == null || Number.isNaN(n)) return '—'
  return `${Number(n).toFixed(0)}${unit}`
}

function fmtSpeed(n: number, unit: string): string {
  return `${Math.round(n)} ${unit}`
}

function windLine(day: WeatherDay | undefined, windUnit: string, currentDir?: string | null, currentSpeed?: number): string {
  const high = day?.wind_speed_max
  const low = day?.wind_speed_min
  const dir = currentDir || day?.wind_direction
  let speeds: string | null = null
  if (high != null && low != null && !Number.isNaN(high) && !Number.isNaN(low)) {
    const hi = Math.round(Number(high))
    const lo = Math.round(Number(low))
    speeds = hi === lo ? fmtSpeed(hi, windUnit) : `${hi}/${lo} ${windUnit}`
  } else if (currentSpeed != null) {
    speeds = fmtSpeed(Number(currentSpeed), windUnit)
  } else if (high != null) {
    speeds = fmtSpeed(Number(high), windUnit)
  }
  if (!speeds) return '—'
  return dir ? `${speeds} ${dir}` : speeds
}

function rainLine(day: WeatherDay | undefined, currentChance?: number | null): string {
  const high = day?.rain_chance_high_percent ?? day?.rain_chance_percent
  const low = day?.rain_chance_low_percent
  if (high != null && low != null && !Number.isNaN(Number(high)) && !Number.isNaN(Number(low))) {
    const hi = Math.round(Number(high))
    const lo = Math.round(Number(low))
    return hi === lo ? `${hi}%` : `${hi}%/${lo}%`
  }
  const n = high ?? currentChance
  if (n == null || Number.isNaN(Number(n))) return '—'
  return `${Math.round(Number(n))}%`
}

function uvParts(day: WeatherDay | undefined, currentUv?: number | null, currentCat?: string | null): { value: string; category: string | null } {
  const uv = currentUv ?? day?.uv_index_max
  if (uv == null) return { value: '—', category: null }
  return { value: Number(uv).toFixed(0), category: currentCat || day?.uv_category || null }
}

function aqiTone(category?: string | null): 'ok' | 'warn' | 'error' {
  const c = (category || '').toLowerCase()
  if (c === 'good') return 'ok'
  if (c === 'moderate') return 'warn'
  if (!c) return 'warn'
  return 'error'
}

function pollenTone(category?: string | null): 'ok' | 'warn' | 'error' {
  const c = (category || '').toLowerCase()
  if (!c || c === 'none' || c === 'low') return 'ok'
  if (c === 'moderate') return 'warn'
  return 'error'
}

function alertTone(severity?: string): 'error' | 'warn' {
  const s = (severity || '').toLowerCase()
  return s === 'extreme' || s === 'severe' ? 'error' : 'warn'
}

export function WeatherCard({ hosts }: { hosts: HostSummary[] }) {
  const picked = pickWeather(hosts)
  const data = (picked?.view.data || {}) as WeatherData
  const days = weatherDays(data)
  const [dayIndex, setDayIndex] = useState(0)
  const todayDate = days[0]?.date

  useEffect(() => {
    setDayIndex(0)
  }, [todayDate])

  if (!picked) return null
  const { view } = picked
  const cur = data.current
  const index = Math.min(dayIndex, Math.max(0, days.length - 1))
  const day = days[index]
  const isToday = index === 0
  const aqi = data.aqi
  const pollen = data.pollen
  const alerts = data.alerts || []
  const unit = data.temperature_unit === 'celsius' ? '°C' : '°F'
  const windUnit = data.wind_speed_unit === 'kmh' ? 'km/h' : 'mph'
  const tone = view.quality === 'ok' && !view.stale ? 'ok' : 'warn'
  const headline = isToday ? cur?.summary || day?.summary || '—' : day?.summary || '—'
  const headlineTemp = isToday ? fmtTemp(cur?.temperature, unit) : fmtTemp(day?.high, unit)
  const uv = uvParts(day, isToday ? cur?.uv_index : undefined, isToday ? cur?.uv_category : undefined)
  return (
    <div className={`card weather-card ${view.stale ? 'stale' : ''}`}>
      <div className="card-title-row">
        <strong>{data.label || 'Weather'}</strong>
        {days.length > 1 && (
          <div className="day-pager no-swipe">
            <button
              type="button"
              className="btn icon"
              aria-label="Previous day"
              disabled={index <= 0}
              onClick={() => setDayIndex((n) => Math.max(0, n - 1))}
            >
              ‹
            </button>
            <span className="day-label">{weatherDayLabel(day?.date, index)}</span>
            <button
              type="button"
              className="btn icon"
              aria-label="Next day"
              disabled={index >= days.length - 1}
              onClick={() => setDayIndex((n) => Math.min(days.length - 1, n + 1))}
            >
              ›
            </button>
          </div>
        )}
        <span className={`badge ${tone}`}>{timeAgo(view.observed_at)}</span>
      </div>
      {alerts.length > 0 && (
        <ul className="plain-list" style={{ marginTop: 10 }}>
          {alerts.map((a, i) => (
            <li key={`${a.event}-${i}`} className={alertTone(a.severity)}>
              <strong>{a.event || 'Alert'}</strong>
              {a.severity ? ` · ${a.severity}` : ''}
            </li>
          ))}
        </ul>
      )}
      <div className="summary-strip weather-strip" style={{ marginTop: 12 }}>
        <div>
          <div className="muted small">{headline}</div>
          <div className="big">{headlineTemp}</div>
        </div>
        <div>
          <div className="muted small">High / Low</div>
          <div className="big">
            {day?.high != null || day?.low != null
              ? `${fmtTemp(day?.high, unit)}/${fmtTemp(day?.low, unit)}`
              : '—'}
          </div>
        </div>
        <div>
          <div className="muted small">Wind</div>
          <div className="big">
            {windLine(day, windUnit, isToday ? cur?.wind_direction : day?.wind_direction, isToday ? cur?.wind_speed : undefined)}
          </div>
        </div>
        <div>
          <div className="muted small">Rain</div>
          <div className="big">{rainLine(day, isToday ? cur?.rain_chance_percent : undefined)}</div>
        </div>
        <div>
          <div className="muted small">UV</div>
          <div className="big">{uv.value}</div>
          {uv.category && <div className="muted small">{uv.category}</div>}
        </div>
        {isToday && (
          <div>
            <div className="muted small">AQI</div>
            <div className={`big ${aqi?.category ? aqiTone(aqi.category) : ''}`}>
              {aqi?.us_aqi != null ? Number(aqi.us_aqi).toFixed(0) : '—'}
            </div>
            {aqi?.category && <div className="muted small">{aqi.category}</div>}
          </div>
        )}
        {isToday && pollen?.category && (
          <div>
            <div className="muted small">Pollen</div>
            <div className={`big ${pollenTone(pollen.category)}`}>{pollen.category}</div>
            {pollen.dominant && <div className="muted small">{pollen.dominant}</div>}
          </div>
        )}
      </div>
      <div className="muted small" style={{ marginTop: 12 }}>
        {(isToday
          ? [
              cur?.feels_like != null ? `Feels ${fmtTemp(cur.feels_like, unit)}` : '',
              cur?.humidity_percent != null ? `Humidity ${cur.humidity_percent}%` : '',
              cur?.wind_speed != null ? `Now ${Number(cur.wind_speed).toFixed(0)} ${windUnit}` : '',
              cur?.wind_gusts != null ? `Gusts ${Number(cur.wind_gusts).toFixed(0)} ${windUnit}` : '',
              day?.wind_gusts_max != null &&
              (cur?.wind_gusts == null || Math.round(Number(day.wind_gusts_max)) !== Math.round(Number(cur.wind_gusts)))
                ? `Gusts high ${Number(day.wind_gusts_max).toFixed(0)} ${windUnit}`
                : '',
            ]
          : [day?.wind_gusts_max != null ? `Gusts high ${Number(day.wind_gusts_max).toFixed(0)} ${windUnit}` : ''])
          .filter(Boolean)
          .join(' · ') || '—'}
      </div>
      {view.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
    </div>
  )
}

export default function WeatherPage({ hosts }: ModulePageProps) {
  return (
    <div className="page">
      <header className="page-header">
        <h1>Weather</h1>
        <p className="muted">Shown on Overview</p>
      </header>
      <WeatherCard hosts={hosts} />
      {!pickWeather(hosts) && (
        <div className="card empty">Enable the weather module on any host to show it on Overview.</div>
      )}
    </div>
  )
}
