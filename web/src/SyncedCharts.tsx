import { createContext, memo, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ComponentProps, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

export type SimpleChartPoint = { t: string; v: number | null; ts?: number }

const MIN_REPORT_GAP_MS = 15 * 60 * 1000
const MAX_REPORT_GAP_MS = 2 * 60 * 60 * 1000

export function chartGapThresholdMs(timestamps: number[]): number {
  const deltas: number[] = []
  for (let i = 1; i < timestamps.length; i++) {
    const delta = timestamps[i] - timestamps[i - 1]
    if (delta > 0) deltas.push(delta)
  }
  if (!deltas.length) return 30 * 60 * 1000
  const sorted = [...deltas].sort((a, b) => a - b)
  const median = sorted[Math.floor(sorted.length / 2)]
  return Math.min(MAX_REPORT_GAP_MS, Math.max(MIN_REPORT_GAP_MS, median * 3))
}

/** Insert nulls so Recharts does not draw through long stretches with no samples (host off). */
export function breakChartGaps(points: SimpleChartPoint[], now = Date.now()): SimpleChartPoint[] {
  const timed = points.filter((p) => typeof p.ts === 'number' && Number.isFinite(p.ts))
  if (timed.length === 0) return points
  const threshold = chartGapThresholdMs(timed.map((p) => p.ts as number))
  const out: SimpleChartPoint[] = []
  for (let i = 0; i < timed.length; i++) {
    const point = timed[i]
    if (i > 0) {
      const prev = timed[i - 1]
      if ((point.ts as number) - (prev.ts as number) > threshold) {
        out.push({ ts: (prev.ts as number) + 1, t: '', v: null })
      }
    }
    out.push(point)
  }
  const last = timed[timed.length - 1]
  if (now - (last.ts as number) > threshold) {
    out.push({ ts: now, t: '', v: null })
  }
  return out
}

export function breakKeyedChartGaps<T extends { ts: number; t: string }>(rows: T[], now = Date.now()): T[] {
  if (rows.length === 0) return rows
  const threshold = chartGapThresholdMs(rows.map((r) => r.ts))
  const gapRow = (ts: number, template: T): T => {
    const row: Record<string, unknown> = { ts, t: '' }
    for (const key of Object.keys(template)) {
      if (key !== 'ts' && key !== 't') row[key] = null
    }
    return row as T
  }
  const out: T[] = []
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i]
    if (i > 0 && row.ts - rows[i - 1].ts > threshold) {
      out.push(gapRow(rows[i - 1].ts + 1, row))
    }
    out.push(row)
  }
  const last = rows[rows.length - 1]
  if (now - last.ts > threshold) {
    out.push(gapRow(now, last))
  }
  return out
}

type TimeRange = [number, number]

type ChartSyncValue = {
  activeTs: number | null
  xDomain: TimeRange | null
  setActiveTs: (ts: number | null) => void
  reportRange: (id: string, range: TimeRange | null) => void
}

const ChartSyncContext = createContext<ChartSyncValue | null>(null)

export function timeRange(points: { ts?: number }[]): TimeRange | null {
  let min = Infinity
  let max = -Infinity
  for (const p of points) {
    if (typeof p.ts !== 'number' || !Number.isFinite(p.ts)) continue
    if (p.ts < min) min = p.ts
    if (p.ts > max) max = p.ts
  }
  if (!Number.isFinite(min) || !Number.isFinite(max)) return null
  return [min, max]
}

export function unionTimeRange(ranges: Array<TimeRange | null | undefined>): TimeRange | null {
  let min = Infinity
  let max = -Infinity
  for (const r of ranges) {
    if (!r) continue
    if (r[0] < min) min = r[0]
    if (r[1] > max) max = r[1]
  }
  if (!Number.isFinite(min) || !Number.isFinite(max)) return null
  return [min, max]
}

function pointHasValue(point: { ts?: number; v?: number | null; t?: string; [key: string]: unknown }): boolean {
  if (typeof point.ts !== 'number' || !Number.isFinite(point.ts)) return false
  if ('v' in point) return point.v != null && Number.isFinite(Number(point.v))
  const keys = Object.keys(point).filter((key) => key !== 'ts' && key !== 't')
  if (keys.length === 0) return true
  return keys.some((key) => typeof point[key] === 'number' && Number.isFinite(point[key] as number))
}

export function nearestTimeIndex(points: { ts?: number; v?: number | null }[], ts: number): number {
  let best = -1
  let bestDist = Infinity
  for (let i = 0; i < points.length; i++) {
    const point = points[i]
    if (!point || !pointHasValue(point)) continue
    const value = point.ts as number
    const dist = Math.abs(value - ts)
    if (dist < bestDist) {
      bestDist = dist
      best = i
    }
  }
  return best
}

export function tooltipIndexForTs(
  points: { ts?: number }[],
  ts: number,
  domain: TimeRange | null,
): number | undefined {
  const index = nearestTimeIndex(points, ts)
  if (index < 0) return undefined
  const value = points[index]?.ts
  if (typeof value !== 'number') return undefined
  const span = domain ? Math.max(1, domain[1] - domain[0]) : 24 * 60 * 60 * 1000
  const maxDist = Math.max(span * 0.03, 20 * 60 * 1000)
  if (Math.abs(value - ts) > maxDist) return undefined
  return index
}

export function plotRect(root: Element): DOMRect | null {
  const plot = root.querySelector('.recharts-cartesian-grid') || root.querySelector('.recharts-surface') || root
  const rect = plot.getBoundingClientRect()
  return rect.width > 0 ? rect : null
}

export function tsFromClientX(clientX: number, rect: DOMRect, domain: TimeRange): number {
  const t = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width))
  return domain[0] + t * (domain[1] - domain[0])
}

export function chartGridClass(count: number): string {
  const n = Math.min(6, Math.max(1, count))
  return `chart-grid chart-grid-rows chart-grid-${n}`
}

export function ChartSyncGroup({
  id,
  className = 'chart-grid',
  children,
}: {
  id?: string
  className?: string
  children: ReactNode
}) {
  const reactId = useId()
  const groupId = id || reactId
  const rootRef = useRef<HTMLDivElement>(null)
  const [activeTs, setActiveTs] = useState<number | null>(null)
  const [ranges, setRanges] = useState<Record<string, TimeRange>>({})

  const reportRange = useCallback((chartId: string, range: TimeRange | null) => {
    setRanges((prev) => {
      if (range == null) {
        if (!(chartId in prev)) return prev
        const next = { ...prev }
        delete next[chartId]
        return next
      }
      const cur = prev[chartId]
      if (cur && cur[0] === range[0] && cur[1] === range[1]) return prev
      return { ...prev, [chartId]: range }
    })
  }, [])

  const xDomain = useMemo(() => unionTimeRange(Object.values(ranges)), [ranges])

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      const root = rootRef.current
      if (!root) return
      const target = event.target
      if (target instanceof Node && root.contains(target)) return
      setActiveTs(null)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [])

  const value = useMemo<ChartSyncValue>(
    () => ({ activeTs, xDomain, setActiveTs, reportRange }),
    [activeTs, xDomain, reportRange],
  )

  return (
    <div ref={rootRef} className={`${className} chart-sync-group no-swipe`.trim()} data-chart-sync={groupId}>
      <ChartSyncContext.Provider value={value}>{children}</ChartSyncContext.Provider>
    </div>
  )
}

export function useChartSync(): ChartSyncValue | null {
  return useContext(ChartSyncContext)
}

export function useChartTimeDomain(points: { ts?: number }[]): TimeRange | undefined {
  const sync = useContext(ChartSyncContext)
  const id = useId()
  const local = useMemo(() => timeRange(points), [points])
  const reportRange = sync?.reportRange
  const min = local?.[0]
  const max = local?.[1]
  useEffect(() => {
    if (!reportRange) return
    reportRange(id, min != null && max != null ? [min, max] : null)
    return () => reportRange(id, null)
  }, [reportRange, id, min, max])
  return sync?.xDomain ?? local ?? undefined
}

export function useChartScrub(points: { ts?: number }[]) {
  const sync = useContext(ChartSyncContext)
  const xDomain = useChartTimeDomain(points)
  const activeTs = sync?.activeTs ?? null
  const defaultIndex = activeTs == null ? undefined : tooltipIndexForTs(points, activeTs, xDomain ?? null)
  return { xDomain, activeTs, defaultIndex }
}

/** @deprecated use useChartScrub */
export function useSyncedChartProps(): { xDomain?: TimeRange } {
  const sync = useContext(ChartSyncContext)
  return sync?.xDomain ? { xDomain: sync.xDomain } : {}
}

export function SyncedTooltip({
  unit,
  labelFromPayload = true,
  ...rest
}: {
  unit?: string
  labelFromPayload?: boolean
} & ComponentProps<typeof Tooltip>) {
  return (
    <Tooltip
      formatter={(value) => {
        if (value == null || value === '') return ['—', '']
        const n = Number(value)
        const text = Number.isFinite(n) ? n.toFixed(1) : String(value)
        return unit ? [`${text} ${unit}`, ''] : [text, '']
      }}
      labelFormatter={
        labelFromPayload
          ? (_label, payload) => {
              const row = payload?.[0]?.payload as { t?: string } | undefined
              return row?.t || String(_label ?? '')
            }
          : undefined
      }
      isAnimationActive={false}
      {...rest}
      trigger="hover"
      cursor={false}
    />
  )
}

export function SyncedCursor() {
  const sync = useContext(ChartSyncContext)
  if (sync?.activeTs == null) return null
  return <ReferenceLine x={sync.activeTs} stroke="rgba(232,238,252,0.45)" strokeWidth={1} ifOverflow="hidden" />
}

export function suppressChartNativeSelect(event: { preventDefault: () => void }) {
  event.preventDefault()
}

export function ChartSurface({
  children,
  className = 'chart-wrap',
}: {
  children: ReactNode
  className?: string
}) {
  const sync = useContext(ChartSyncContext)
  const rootRef = useRef<HTMLDivElement>(null)
  const capturing = useRef(false)

  const scrubTo = (clientX: number) => {
    const root = rootRef.current
    const domain = sync?.xDomain
    if (!root || !domain || !sync) return
    const rect = plotRect(root)
    if (!rect) return
    sync.setActiveTs(tsFromClientX(clientX, rect, domain))
  }

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault()
    if (event.pointerType === 'touch' || event.pointerType === 'pen') {
      capturing.current = true
      event.currentTarget.setPointerCapture?.(event.pointerId)
    }
    scrubTo(event.clientX)
  }

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.pointerType === 'mouse' || capturing.current) {
      scrubTo(event.clientX)
    }
  }

  const endScrub = () => {
    capturing.current = false
  }

  return (
    <div ref={rootRef} className={className} onMouseDown={suppressChartNativeSelect}>
      {children}
      {sync ? (
        <div
          className="chart-scrub"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={endScrub}
          onPointerCancel={endScrub}
        />
      ) : null}
    </div>
  )
}

export const STATIC_CHART = { isAnimationActive: false } as const
export const CHART_LINE_TYPE = 'linear' as const
export const CHART_GRID = { stroke: 'rgba(255,255,255,0.08)' } as const
export const SIMPLE_CHART_HEIGHT = 156

export const SimpleChartCard = memo(function SimpleChartCard({
  title,
  data,
  color,
  domain,
  height = SIMPLE_CHART_HEIGHT,
  unit,
  empty = 'No history yet',
  minPoints = 1,
  yAxisWidth = 36,
}: {
  title: string
  data: SimpleChartPoint[]
  color: string
  domain: [number | string, number | string]
  height?: number
  unit?: string
  empty?: string
  minPoints?: number
  yAxisWidth?: number
}) {
  const plotted = useMemo(() => breakChartGaps(data), [data])
  const { xDomain, defaultIndex } = useChartScrub(plotted)
  const valueCount = plotted.filter((d) => d.v != null).length
  const xKey = plotted.length > 0 && plotted.every((d) => typeof d.ts === 'number') ? 'ts' : 't'
  return (
    <div className="card chart-card no-swipe" onMouseDown={suppressChartNativeSelect}>
      <div className="card-title-row"><strong>{title}</strong></div>
      <ChartSurface>
        {valueCount < minPoints ? (
          <div className="muted">{empty}</div>
        ) : (
          <ResponsiveContainer width="100%" height={height}>
            <LineChart data={plotted} {...STATIC_CHART}>
              <CartesianGrid {...CHART_GRID} />
              <XAxis
                dataKey={xKey}
                hide
                type={xKey === 'ts' ? 'number' : 'category'}
                domain={xKey === 'ts' ? (xDomain ?? ['dataMin', 'dataMax']) : undefined}
              />
              <YAxis domain={domain} width={yAxisWidth} stroke="#8b93a7" allowDecimals={false} />
              <SyncedCursor />
              <SyncedTooltip unit={unit} defaultIndex={defaultIndex} />
              <Line type={CHART_LINE_TYPE} dataKey="v" stroke={color} dot={false} activeDot={false} strokeWidth={2} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </ChartSurface>
    </div>
  )
})

export function historyChartPoint(
  observedAt: string,
  value: number,
  tOpts?: Intl.DateTimeFormatOptions,
): SimpleChartPoint {
  const d = new Date(observedAt)
  return {
    ts: d.getTime(),
    t: d.toLocaleString([], tOpts || { hour: 'numeric', minute: '2-digit' }),
    v: Number(value.toFixed(1)),
  }
}
