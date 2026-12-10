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

type TokenTotals = {
  requests?: number
  prompt?: number
  output?: number
  cache?: number
  total?: number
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
  tokens?: {
    session?: TokenTotals
    lifetime?: TokenTotals
  }
  model_id?: string | null
  opencode_up?: boolean
  openchamber_up?: boolean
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

const CHARTS: Array<{
  metric: string
  title: string
  color: string
  unit: string
  scale?: number
  domain: (max: number) => [number, number]
}> = [
  { metric: 'kestrel.gpu_util_percent', title: 'GPU utilization', color: '#55c7e8', unit: '%', domain: () => [0, 100] },
  { metric: 'kestrel.vram_mib', title: 'VRAM allocation', color: '#b092ff', unit: 'GB', scale: 1 / 1024, domain: (max) => [0, Math.max(32, max * 1.12)] },
  { metric: 'kestrel.gpu_temp_c', title: 'GPU temperature', color: '#f5a262', unit: '°C', domain: () => [20, 100] },
  { metric: 'kestrel.power_w', title: 'Board power', color: '#f2c66d', unit: 'W', domain: () => [0, 600] },
  { metric: 'kestrel.decode_tps', title: 'Local decode throughput', color: '#54d69a', unit: 'tok/s', domain: (max) => [0, Math.max(200, max * 1.12)] },
]

// Returns null on failure so callers can keep the previous samples.
async function loadMetric(hostId: string, metric: string): Promise<HistorySample[] | null> {
  try {
    const res = await client.history(hostId, metric, 1, 400)
    const cutoff = Date.now() - WINDOW_MS
    return (res.samples || []).filter((s) => new Date(s.observed_at).getTime() >= cutoff)
  } catch {
    return null
  }
}

function chartData(samples: HistorySample[], scale = 1, now = Date.now()) {
  const start = now - WINDOW_MS
  const points = samples.map((s) => historyChartPoint(s.observed_at, s.value * scale, { minute: '2-digit', second: '2-digit' }))
  return [
    { ts: start, t: '-3:00', v: null },
    ...points,
    { ts: now, t: 'now', v: null },
  ]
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
        <p className="muted">Local NInfer, OpenCode, and OpenChamber on this PC</p>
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

function tokenLine(label: string, totals?: TokenTotals): string | null {
  if (!totals || (totals.requests == null && totals.total == null)) return null
  const total = Math.round(totals.total || 0).toLocaleString()
  const prompt = Math.round(totals.prompt || 0).toLocaleString()
  const output = Math.round(totals.output || 0).toLocaleString()
  const requests = Math.round(totals.requests || 0).toLocaleString()
  return `${label} ${total} tokens · ${prompt} prompt · ${output} output · ${requests} req`
}

function KestrelCard({ host, view }: { host: HostSummary; view: ModuleDataView }) {
  const data = (view.data || {}) as KestrelData
  const [history, setHistory] = useState<Record<string, HistorySample[]>>({})

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      if (document.hidden) return
      try {
        const rows = await Promise.all(CHARTS.map((c) => loadMetric(host.id, c.metric)))
        if (cancelled) return
        setHistory((prev) => {
          const next: Record<string, HistorySample[]> = {}
          CHARTS.forEach((c, i) => {
            next[c.metric] = rows[i] ?? prev[c.metric] ?? []
          })
          return next
        })
      } catch {
        // keep prior data
      }
    }
    const onVisibility = () => {
      if (!document.hidden) void load()
    }
    void load()
    const timer = window.setInterval(load, 15000)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisibility)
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
          <Stat label="OpenCode" value={data.opencode_up ? 'Up' : 'Down'} ok={!!data.opencode_up} />
          <Stat label="OpenChamber" value={data.openchamber_up ? 'Open' : 'Closed'} ok={!!data.openchamber_up} />
          <Stat label="Decode" value={data.decode_tps != null ? `${Number(data.decode_tps).toFixed(0)} tok/s` : '—'} />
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
        {(tokenLine('Session', data.tokens?.session) || tokenLine('All-time', data.tokens?.lifetime)) && (
          <div className="muted small" style={{ marginTop: 8 }}>
            {tokenLine('Session', data.tokens?.session) && <div>{tokenLine('Session', data.tokens?.session)}</div>}
            {tokenLine('All-time', data.tokens?.lifetime) && <div>{tokenLine('All-time', data.tokens?.lifetime)}</div>}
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
            yAxisWidth={48}
            minPoints={1}
            empty="Collecting telemetry…"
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
