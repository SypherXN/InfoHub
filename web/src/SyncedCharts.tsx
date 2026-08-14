import { createContext, useContext, useEffect, useId, useRef, useState, type ComponentProps, type ReactNode } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

type SyncMethod = 'index' | 'value'

type ChartSyncValue = {
  syncId: string
  syncMethod: SyncMethod
}

const ChartSyncContext = createContext<ChartSyncValue | null>(null)

export function useSyncedChartProps(): { syncId?: string; syncMethod?: SyncMethod } {
  const sync = useContext(ChartSyncContext)
  if (!sync) return {}
  return { syncId: sync.syncId, syncMethod: sync.syncMethod }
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
  const [epoch, setEpoch] = useState(0)

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      const root = rootRef.current
      if (!root) return
      const target = event.target
      if (target instanceof Node && root.contains(target)) return
      setEpoch((n) => n + 1)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [])

  return (
    <div ref={rootRef} className={`${className} chart-sync-group no-swipe`.trim()} data-chart-sync={groupId}>
      <ChartSyncContext.Provider value={{ syncId: `${groupId}:${epoch}`, syncMethod: 'value' }}>
        {children}
      </ChartSyncContext.Provider>
    </div>
  )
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
      trigger="click"
      cursor={{ stroke: 'rgba(232,238,252,0.45)', strokeWidth: 1 }}
      formatter={(value) => {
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
      {...rest}
    />
  )
}

export type SimpleChartPoint = { t: string; v: number; ts?: number }

export function SimpleChartCard({
  title,
  data,
  color,
  domain,
  height = 180,
  unit,
  empty = 'No history yet',
  minPoints = 1,
}: {
  title: string
  data: SimpleChartPoint[]
  color: string
  domain: [number | string, number | string]
  height?: number
  unit?: string
  empty?: string
  minPoints?: number
}) {
  const chartProps = useSyncedChartProps()
  const xKey = data.length > 0 && data.every((d) => typeof d.ts === 'number') ? 'ts' : 't'
  return (
    <div className="card chart-card no-swipe">
      <div className="card-title-row"><strong>{title}</strong></div>
      <div className="chart-wrap">
        {data.length < minPoints ? (
          <div className="muted">{empty}</div>
        ) : (
          <ResponsiveContainer width="100%" height={height}>
            <LineChart key={chartProps.syncId || 'solo'} data={data} {...chartProps}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
              <XAxis
                dataKey={xKey}
                hide
                type={xKey === 'ts' ? 'number' : 'category'}
                domain={xKey === 'ts' ? ['dataMin', 'dataMax'] : undefined}
              />
              <YAxis domain={domain} width={36} stroke="#8b93a7" />
              <SyncedTooltip unit={unit} />
              <Line type="monotone" dataKey="v" stroke={color} dot={false} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  )
}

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
