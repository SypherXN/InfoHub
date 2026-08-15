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
import { client, type HistorySample, type HostSummary } from '../api'
import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'
import {
  SPEED_DOWN,
  SPEED_PING,
  SPEED_UP,
  formatSpeedTick,
  hostChartColor,
  mergeSpeedSeries,
  type SpeedChartRow,
} from '../speedHistory'
import { ChartSurface, ChartSyncGroup, STATIC_CHART, CHART_LINE_TYPE, CHART_GRID, SyncedCursor, SyncedTooltip, breakKeyedChartGaps, suppressChartNativeSelect, useChartScrub } from '../SyncedCharts'

type SpeedData = {
  mode?: string
  result?: {
    provider?: string
    download_mbps?: number | null
    upload_mbps?: number | null
    ping_ms?: number | null
    server?: string | null
  } | null
}

const HISTORY_HOURS = 168

export function speedtestEnabled(host: HostSummary): boolean {
  return (host.modules || []).some((m) => m.id === 'speedtest' && m.enabled)
}

export function SpeedtestSection({ host }: { host: HostSummary }) {
  const enabled = speedtestEnabled(host)
  const view = host.module_data?.speedtest
  const [down, setDown] = useState<HistorySample[]>([])
  const [up, setUp] = useState<HistorySample[]>([])
  const [ping, setPing] = useState<HistorySample[]>([])

  useEffect(() => {
    if (!enabled) {
      setDown([])
      setUp([])
      setPing([])
      return
    }
    let cancelled = false
    ;(async () => {
      const [d, u, p] = await Promise.all([
        loadSpeedHistory(host.id, SPEED_DOWN),
        loadSpeedHistory(host.id, SPEED_UP),
        loadSpeedHistory(host.id, SPEED_PING),
      ])
      if (!cancelled) {
        setDown(d)
        setUp(u)
        setPing(p)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [host.id, enabled])

  const hostnames = useMemo(() => [host.hostname], [host.hostname])
  const downChart = useMemo(
    () => mergeSpeedSeries([{ host: host.hostname, samples: down }]),
    [host.hostname, down],
  )
  const upChart = useMemo(
    () => mergeSpeedSeries([{ host: host.hostname, samples: up }]),
    [host.hostname, up],
  )
  const pingChart = useMemo(
    () => mergeSpeedSeries([{ host: host.hostname, samples: ping }]),
    [host.hostname, ping],
  )

  if (!enabled) return null

  const data = ((view?.data || {}) as SpeedData)
  const r = data.result
  const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'

  return (
    <>
      <div className={`card ${view?.stale ? 'stale' : ''}`} style={{ marginTop: 12 }}>
        <div className="card-title-row">
          <strong>Speedtest</strong>
          <span className={`badge ${view ? tone : 'warn'}`}>
            {view ? `${view.quality} · ${timeAgo(view.observed_at)}` : 'Waiting for first sample'}
          </span>
        </div>
        <div className="muted small">
          {r?.provider || data.mode || 'hourly sample'}
          {r?.server ? ` · ${r.server}` : ''}
        </div>
        <div className="stat-row" style={{ marginTop: 16 }}>
          <Stat label="Down" value={r?.download_mbps != null ? `${r.download_mbps} Mbps` : '—'} />
          <Stat label="Up" value={r?.upload_mbps != null ? `${r.upload_mbps} Mbps` : '—'} />
          <Stat label="Ping" value={r?.ping_ms != null ? `${Number(r.ping_ms).toFixed(0)} ms` : '—'} />
        </div>
        {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
      </div>
      <ChartSyncGroup id={`speed-${host.id}`}>
        <SpeedChart title="Download Mbps (7d)" data={downChart} hosts={hostnames} unit="Mbps" />
        <SpeedChart title="Upload Mbps (7d)" data={upChart} hosts={hostnames} unit="Mbps" />
        <SpeedChart title="Ping ms (7d)" data={pingChart} hosts={hostnames} unit="ms" />
      </ChartSyncGroup>
    </>
  )
}

export default function SpeedtestPage({ hosts, selectedHostId }: ModulePageProps) {
  const host = hosts.find((h) => h.id === selectedHostId) || hosts[0]
  if (!host) {
    return (
      <div className="page">
        <header className="page-header"><h1>Speedtest</h1></header>
        <div className="card empty">Enable the speedtest module (default hourly) on a host.</div>
      </div>
    )
  }
  return (
    <div className="page">
      <header className="page-header">
        <h1>Speedtest</h1>
        <p className="muted">Shown on the System tab</p>
      </header>
      <SpeedtestSection host={host} />
    </div>
  )
}

function SpeedChart({
  title,
  data,
  hosts,
  unit,
}: {
  title: string
  data: SpeedChartRow[]
  hosts: string[]
  unit: string
}) {
  const plotted = useMemo(() => breakKeyedChartGaps(data), [data])
  const { xDomain, defaultIndex } = useChartScrub(plotted)
  return (
    <div className="card chart-card no-swipe" onMouseDown={suppressChartNativeSelect}>
      <div className="card-title-row"><strong>{title}</strong></div>
      <ChartSurface>
        {data.length === 0 ? (
          <div className="muted">History starts with the next hourly sample</div>
        ) : (
          <ResponsiveContainer width="100%" height={168}>
            <LineChart data={plotted} {...STATIC_CHART}>
              <CartesianGrid {...CHART_GRID} />
              <XAxis
                dataKey="ts"
                type="number"
                domain={xDomain ?? ['dataMin', 'dataMax']}
                stroke="#8b93a7"
                minTickGap={40}
                tick={{ fontSize: 11 }}
                tickFormatter={(v) => formatSpeedTick(v)}
              />
              <YAxis width={48} stroke="#8b93a7" domain={['auto', 'auto']} />
              <SyncedCursor />
              <SyncedTooltip
                defaultIndex={defaultIndex}
                formatter={(value) => {
                  if (value == null || value === '') return ['—', '']
                  return [`${Number(value).toFixed(1)} ${unit}`, '']
                }}
              />
              {hosts.length > 1 && <Legend />}
              {hosts.map((name, i) => (
                <Line
                  key={name}
                  type={CHART_LINE_TYPE}
                  dataKey={name}
                  name={name}
                  stroke={hostChartColor(i)}
                  strokeWidth={2}
                  dot={false}
                  activeDot={false}
                  isAnimationActive={false}
                  connectNulls={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        )}
      </ChartSurface>
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className="stat-value">{value}</div>
    </div>
  )
}

async function loadSpeedHistory(hostId: string, metric: string): Promise<HistorySample[]> {
  try {
    const res = await client.history(hostId, metric, HISTORY_HOURS, HISTORY_HOURS)
    return res.samples || []
  } catch {
    return []
  }
}
