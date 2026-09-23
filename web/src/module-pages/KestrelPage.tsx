import { useEffect, useMemo, useState } from 'react'
import { client, type HistorySample, type HostSummary, type ModuleDataView } from '../api'
import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'
import { ChartSyncGroup, SimpleChartCard, chartGridClass, historyChartPoint } from '../SyncedCharts'

type GpuInfo = {
  name?: string | null
  mem_used_mib?: number | null
  mem_total_mib?: number | null
  mem_free_mib?: number | null
  util_percent?: number | null
  power_w?: number | null
  temp_c?: number | null
}

export type KestrelData = {
  source?: string
  fetched_at?: string
  ninfer_up?: boolean
  shim_up?: boolean
  listen_addr?: string | null
  listen_class?: string | null
  profile?: string | null
  vision?: boolean
  dflash2?: boolean
  decode_tps?: number | null
  model_id?: string | null
  chatgpt_running?: boolean
  backend?: string | null
  gpu?: GpuInfo | null
}

function fmtMib(v?: number | null): string {
  if (v == null || Number.isNaN(v)) return '—'
  return v >= 1024 ? `${(v / 1024).toFixed(1)} GB` : `${Math.round(v)} MiB`
}

function gpuLine(gpu?: GpuInfo | null): string | null {
  if (!gpu) return null
  const parts = [
    gpu.name || 'GPU',
    gpu.mem_used_mib != null && gpu.mem_total_mib != null
      ? `${fmtMib(gpu.mem_used_mib)} / ${fmtMib(gpu.mem_total_mib)}`
      : '',
    gpu.util_percent != null ? `${Math.round(gpu.util_percent)}%` : '',
    gpu.temp_c != null ? `${Math.round(gpu.temp_c)}°C` : '',
    gpu.power_w != null ? `${Math.round(gpu.power_w)} W` : '',
  ].filter(Boolean)
  return parts.join(' · ') || null
}

const WINDOW_MS = 3 * 60 * 1000
const AXIS_3M: Intl.DateTimeFormatOptions = { hour: 'numeric', minute: '2-digit', second: '2-digit' }

const CHARTS: Array<{
  metric: string
  title: string
  color: string
  unit: string
  scale?: number
  domain: (max: number) => [number, number]
}> = [
  { metric: 'gpu.usage_percent', title: 'GPU utilization (3m)', color: '#55c7e8', unit: '%', domain: () => [0, 100] },
  { metric: 'kestrel.vram_mib', title: 'VRAM allocation (3m)', color: '#b092ff', unit: 'GB', scale: 1 / 1024, domain: (max) => [0, Math.max(32, max * 1.12)] },
  { metric: 'temp.gpu_celsius', title: 'GPU temperature (3m)', color: '#f5a262', unit: '°C', domain: () => [20, 100] },
  { metric: 'kestrel.power_w', title: 'Board power (3m)', color: '#f2c66d', unit: 'W', domain: () => [0, 600] },
  { metric: 'kestrel.decode_tps', title: 'Local decode (3m)', color: '#54d69a', unit: 'tok/s', domain: (max) => [0, Math.max(200, max * 1.12)] },
]

async function loadMetric(hostId: string, metric: string): Promise<HistorySample[]> {
  try {
    const res = await client.history(hostId, metric, 1, 200)
    const cutoff = Date.now() - WINDOW_MS
    return (res.samples || []).filter((s) => new Date(s.observed_at).getTime() >= cutoff)
  } catch {
    return []
  }
}

function chartData(samples: HistorySample[], scale = 1) {
  return samples.map((s) => historyChartPoint(s.observed_at, s.value * scale, AXIS_3M))
}

function chartDomain(chart: (typeof CHARTS)[number], samples: HistorySample[]): [number, number] {
  const scaled = samples.map((s) => s.value * (chart.scale || 1))
  const max = scaled.length ? Math.max(...scaled) : 0
  return chart.domain(max)
}

export default function KestrelPage({ hosts, moduleId = 'kestrel' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Kestrel</h1>
        <p className="muted">Local NInfer and ChatGPT Desktop on this PC</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          Kestrel module not reporting yet. Install it on the Windows PC that runs NInfer and enable it in
          Settings.
        </div>
      )}

      {views.map(({ host, view }) => (
        <KestrelCard key={host.id} host={host} view={view!} />
      ))}
    </div>
  )
}

function KestrelCard({ host, view }: { host: HostSummary; view: ModuleDataView }) {
  const data = (view.data || {}) as KestrelData
  const [history, setHistory] = useState<Record<string, HistorySample[]>>({})

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      const rows = await Promise.all(CHARTS.map((c) => loadMetric(host.id, c.metric)))
      if (!cancelled) {
        const next: Record<string, HistorySample[]> = {}
        CHARTS.forEach((c, i) => {
          next[c.metric] = rows[i]
        })
        setHistory(next)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [host.id])

  const charts = useMemo(
    () =>
      CHARTS.map((c) => {
        const samples = history[c.metric] || []
        return { ...c, data: chartData(samples, c.scale), domain: chartDomain(c, samples) }
      }),
    [history],
  )

  const leak = data.listen_class === 'leak'
  const tone = leak || view.quality === 'error' ? 'error' : view.quality === 'ok' && !view.stale ? 'ok' : 'warn'
  const gpu = gpuLine(data.gpu)

  return (
    <>
      <div className={`card ${view.stale ? 'stale' : ''}`}>
        <div className="card-title-row">
          <strong>{host.hostname}</strong>
          <span className={`badge ${tone}`}>
            {view.quality || 'unknown'} · {timeAgo(view.observed_at || '')}
          </span>
        </div>
        <div className="muted small">{data.model_id || 'Qwen via NInfer'}</div>

        <div className="stat-row" style={{ marginTop: 16 }}>
          <Stat label="NInfer" value={data.ninfer_up ? 'Up' : 'Down'} ok={!!data.ninfer_up} />
          <Stat label="Shim" value={data.shim_up ? 'Up' : 'Down'} ok={!!data.shim_up} />
          <Stat label="Profile" value={data.profile || '—'} />
          <Stat label="Vision" value={data.vision ? 'On' : 'Off'} />
          <Stat label="Spec" value={data.dflash2 ? 'DFlash2' : 'MTP'} />
          <Stat label="Decode" value={data.decode_tps != null ? `${Number(data.decode_tps).toFixed(0)} tok/s` : '—'} />
          <Stat label="ChatGPT" value={data.chatgpt_running ? 'Open' : 'Off'} ok={data.chatgpt_running} />
          <Stat label="Codex" value={data.backend || 'unknown'} />
          <Stat
            label="Listen"
            value={data.listen_class || '—'}
            ok={data.listen_class ? data.listen_class === 'loopback' : undefined}
          />
        </div>

        {gpu && (
          <div className="muted small" style={{ marginTop: 12 }}>
            {gpu}
            {data.listen_addr ? ` · ${data.listen_addr}` : ''}
          </div>
        )}
        {!gpu && data.listen_addr && (
          <div className="muted small" style={{ marginTop: 12 }}>
            {data.listen_addr}
          </div>
        )}

        {view.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
      </div>

      <ChartSyncGroup id={`kestrel-${host.id}`} className={chartGridClass(charts.length)}>
        {charts.map((c) => (
          <SimpleChartCard
            key={c.metric}
            title={c.title}
            data={c.data}
            color={c.color}
            domain={c.domain}
            unit={c.unit}
            minPoints={2}
            empty="No history yet"
          />
        ))}
      </ChartSyncGroup>
    </>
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
