import type { HistorySample } from './api'

export const SPEED_DOWN = 'speedtest.download_mbps'
export const SPEED_UP = 'speedtest.upload_mbps'
export const SPEED_PING = 'speedtest.ping_ms'

const PALETTE = ['#5b8cff', '#3ecf8e', '#f0a05a', '#c084fc', '#ff7b7b']

export function hostChartColor(index: number): string {
  return PALETTE[index % PALETTE.length]
}

export function formatSpeedTick(isoOrMs: string | number): string {
  const d = new Date(isoOrMs)
  return d.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric' })
}

export type SpeedSeries = { host: string; samples: HistorySample[] }

export type SpeedChartRow = {
  t: string
  ts: number
} & Record<string, number | string | null>

export function mergeSpeedSeries(series: SpeedSeries[]): SpeedChartRow[] {
  const byHour = new Map<number, Record<string, number>>()
  for (const s of series) {
    for (const p of s.samples) {
      const d = new Date(p.observed_at)
      d.setMinutes(0, 0, 0)
      d.setSeconds(0, 0)
      const ms = d.getTime()
      if (Number.isNaN(ms)) continue
      let row = byHour.get(ms)
      if (!row) {
        row = {}
        byHour.set(ms, row)
      }
      row[s.host] = Number(p.value)
    }
  }
  return [...byHour.keys()]
    .sort((a, b) => a - b)
    .map((ms) => ({
      ts: ms,
      t: formatSpeedTick(ms),
      ...byHour.get(ms),
    }))
}
