import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'

type WeatherData = {
  label?: string
  temperature_unit?: string
  current?: {
    temperature?: number
    feels_like?: number
    humidity_percent?: number
    wind_speed?: number
    summary?: string
  }
  daily?: Array<{ date?: string; high?: number; low?: number; summary?: string; precipitation?: number }>
}

export default function WeatherPage({ hosts, moduleId = 'weather' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Weather</h1>
        <p className="muted">Open-Meteo forecast for your configured location</p>
      </header>
      {views.length === 0 && (
        <div className="card empty">
          Set <code>latitude</code>/<code>longitude</code> in the weather module config and enable it on a host.
        </div>
      )}
      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as WeatherData
        const cur = data.current
        const unit = data.temperature_unit === 'celsius' ? '°C' : '°F'
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{data.label || host.hostname}</strong>
              <span className={`badge ${tone}`}>{timeAgo(view?.observed_at || '')}</span>
            </div>
            <div className="summary-strip" style={{ marginTop: 12 }}>
              <div>
                <div className="muted small">{cur?.summary || '—'}</div>
                <div className="big">{cur?.temperature != null ? `${Number(cur.temperature).toFixed(0)}${unit}` : '—'}</div>
              </div>
              <div>
                <div className="muted small">Feels like</div>
                <div className="big">{cur?.feels_like != null ? `${Number(cur.feels_like).toFixed(0)}${unit}` : '—'}</div>
              </div>
              <div>
                <div className="muted small">Humidity</div>
                <div className="big">{cur?.humidity_percent != null ? `${cur.humidity_percent}%` : '—'}</div>
              </div>
              <div>
                <div className="muted small">Wind</div>
                <div className="big">{cur?.wind_speed != null ? `${Number(cur.wind_speed).toFixed(0)}` : '—'}</div>
              </div>
            </div>
            <div className="card-grid" style={{ marginTop: 16 }}>
              {(data.daily || []).map((d) => (
                <div key={d.date} className="card" style={{ margin: 0 }}>
                  <div className="card-title-row"><strong>{d.date}</strong></div>
                  <div>{d.summary}</div>
                  <div className="muted small" style={{ marginTop: 6 }}>
                    {d.high != null ? `${Number(d.high).toFixed(0)}${unit}` : '—'} / {d.low != null ? `${Number(d.low).toFixed(0)}${unit}` : '—'}
                  </div>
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
