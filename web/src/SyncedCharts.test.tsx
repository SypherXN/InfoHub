import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import {
  ChartSurface,
  ChartSyncGroup,
  breakChartGaps,
  breakKeyedChartGaps,
  chartGapThresholdMs,
  chartGridClass,
  nearestTimeIndex,
  suppressChartNativeSelect,
  timeRange,
  tooltipIndexForTs,
  tsFromClientX,
  unionTimeRange,
  useChartScrub,
  useChartSync,
  useChartTimeDomain,
} from './SyncedCharts'

function TsProbe() {
  const sync = useChartSync()
  return <div data-testid="ts">{sync?.activeTs ?? 'none'}</div>
}

function DomainProbe() {
  const sync = useChartSync()
  return <div data-testid="domain">{sync?.xDomain ? sync.xDomain.join(',') : 'none'}</div>
}

function RangeReporter({ points }: { points: { ts: number }[] }) {
  useChartTimeDomain(points)
  return null
}

describe('time helpers', () => {
  it('unions a short GPU window onto the longer CPU window', () => {
    const cpu = timeRange([{ ts: 0 }, { ts: 86_400_000 }])
    const gpu = timeRange([{ ts: 80_000_000 }, { ts: 86_400_000 }])
    expect(unionTimeRange([cpu, gpu])).toEqual([0, 86_400_000])
  })

  it('picks the nearest sample by timestamp', () => {
    const points = [{ ts: 10 }, { ts: 20 }, { ts: 40 }]
    expect(nearestTimeIndex(points, 21)).toBe(1)
    expect(nearestTimeIndex(points, 39)).toBe(2)
  })

  it('hides a tooltip when the series has no sample near the scrub time', () => {
    const hour = 60 * 60 * 1000
    const gpu = [{ ts: 80 * hour }, { ts: 90 * hour }]
    const domain: [number, number] = [0, 100 * hour]
    expect(tooltipIndexForTs(gpu, 80 * hour + 60 * 1000, domain)).toBe(0)
    expect(tooltipIndexForTs(gpu, 10 * hour, domain)).toBeUndefined()
  })

  it('skips gap placeholders when picking a tooltip sample', () => {
    const points = [
      { ts: 1000, t: 'a', v: 10 },
      { ts: 1001, t: '', v: null },
      { ts: 20_000_000, t: 'b', v: 20 },
    ]
    expect(nearestTimeIndex(points, 1001)).toBe(0)
    expect(nearestTimeIndex(points, 20_000_000)).toBe(2)
  })

  it('maps a finger position onto the shared time domain', () => {
    const rect = { left: 0, width: 100, top: 0, height: 50 } as DOMRect
    expect(tsFromClientX(0, rect, [1000, 2000])).toBe(1000)
    expect(tsFromClientX(50, rect, [1000, 2000])).toBe(1500)
    expect(tsFromClientX(100, rect, [1000, 2000])).toBe(2000)
  })
})

describe('chartGridClass', () => {
  it('uses 3+2 for five charts and 2x2 for four', () => {
    expect(chartGridClass(5)).toBe('chart-grid chart-grid-rows chart-grid-5')
    expect(chartGridClass(4)).toBe('chart-grid chart-grid-rows chart-grid-4')
    expect(chartGridClass(3)).toBe('chart-grid chart-grid-rows chart-grid-3')
    expect(chartGridClass(2)).toBe('chart-grid chart-grid-rows chart-grid-2')
  })
})

describe('ChartSyncGroup', () => {
  it('keeps the scrub time when pressing inside the group', () => {
    function Setter() {
      const sync = useChartSync()
      return <button type="button" onClick={() => sync?.setActiveTs(1500)}>inside</button>
    }
    render(
      <ChartSyncGroup id="perf">
        <RangeReporter points={[{ ts: 1000 }, { ts: 2000 }]} />
        <Setter />
        <TsProbe />
      </ChartSyncGroup>,
    )
    fireEvent.click(screen.getByText('inside'))
    expect(screen.getByTestId('ts').textContent).toBe('1500')
    fireEvent.pointerDown(screen.getByText('inside'))
    expect(screen.getByTestId('ts').textContent).toBe('1500')
  })

  it('clears the scrub time when pressing outside the group', async () => {
    function Setter() {
      const sync = useChartSync()
      return <button type="button" onClick={() => sync?.setActiveTs(1500)}>set</button>
    }
    render(
      <>
        <ChartSyncGroup id="perf">
          <RangeReporter points={[{ ts: 1000 }, { ts: 2000 }]} />
          <Setter />
          <TsProbe />
        </ChartSyncGroup>
        <button type="button">outside</button>
      </>,
    )
    fireEvent.click(screen.getByText('set'))
    expect(screen.getByTestId('ts').textContent).toBe('1500')
    fireEvent.pointerDown(screen.getByText('outside'))
    expect(screen.getByTestId('ts').textContent).toBe('none')
  })

  it('does not share scrub time across independent groups', () => {
    function Setter() {
      const sync = useChartSync()
      return <button type="button" onClick={() => sync?.setActiveTs(9)}>set</button>
    }
    render(
      <>
        <ChartSyncGroup id="perf">
          <TsProbe />
        </ChartSyncGroup>
        <ChartSyncGroup id="speed">
          <Setter />
          <div data-testid="speed">
            <TsProbe />
          </div>
        </ChartSyncGroup>
      </>,
    )
    fireEvent.click(screen.getByText('set'))
    const values = screen.getAllByTestId('ts').map((el) => el.textContent)
    expect(values[0]).toBe('none')
    expect(values[1]).toBe('9')
  })

  it('clears one group when pressing inside a different group', () => {
    function PerfSetter() {
      const sync = useChartSync()
      return <button type="button" onClick={() => sync?.setActiveTs(3)}>perf-set</button>
    }
    render(
      <>
        <ChartSyncGroup id="perf">
          <PerfSetter />
          <TsProbe />
        </ChartSyncGroup>
        <ChartSyncGroup id="speed">
          <button type="button">speed inside</button>
          <TsProbe />
        </ChartSyncGroup>
      </>,
    )
    fireEvent.click(screen.getByText('perf-set'))
    expect(screen.getAllByTestId('ts')[0].textContent).toBe('3')
    fireEvent.pointerDown(screen.getByText('speed inside'))
    expect(screen.getAllByTestId('ts')[0].textContent).toBe('none')
    expect(screen.getAllByTestId('ts')[1].textContent).toBe('none')
  })

  it('shares one time axis across short and long series', async () => {
    render(
      <ChartSyncGroup id="perf">
        <RangeReporter points={[{ ts: 0 }, { ts: 100 }]} />
        <RangeReporter points={[{ ts: 80 }, { ts: 100 }]} />
        <DomainProbe />
      </ChartSyncGroup>,
    )
    await waitFor(() => expect(screen.getByTestId('domain').textContent).toBe('0,100'))
  })
})

describe('suppressChartNativeSelect', () => {
  it('cancels the native select action', () => {
    const event = { preventDefault: vi.fn() }
    suppressChartNativeSelect(event)
    expect(event.preventDefault).toHaveBeenCalled()
  })
})

describe('chart finger scrub', () => {
  it('updates every chart from whichever graph is dragged', async () => {
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({
      x: 0,
      y: 0,
      top: 0,
      left: 0,
      right: 100,
      bottom: 50,
      width: 100,
      height: 50,
      toJSON: () => ({}),
    } as DOMRect)

    function SecondScrub() {
      const { defaultIndex } = useChartScrub([{ ts: 1000 }, { ts: 2000 }])
      return <div data-testid="idx">{defaultIndex ?? 'none'}</div>
    }

    render(
      <ChartSyncGroup id="perf">
        <RangeReporter points={[{ ts: 1000 }, { ts: 2000 }]} />
        <ChartSurface>
          <div className="recharts-cartesian-grid" />
        </ChartSurface>
        <SecondScrub />
        <TsProbe />
        <DomainProbe />
      </ChartSyncGroup>,
    )

    await waitFor(() => expect(screen.getByTestId('domain').textContent).toBe('1000,2000'))
    const overlay = document.querySelector('.chart-scrub')
    expect(overlay).toBeTruthy()
    fireEvent.pointerDown(overlay as Element, { clientX: 50, pointerType: 'touch', pointerId: 7 })
    expect(screen.getByTestId('ts').textContent).toBe('1500')
    expect(screen.getByTestId('idx').textContent).toBe('0')

    fireEvent.pointerMove(overlay as Element, { clientX: 100, pointerType: 'touch', pointerId: 7 })
    expect(screen.getByTestId('ts').textContent).toBe('2000')
    expect(screen.getByTestId('idx').textContent).toBe('1')
  })
})

describe('breakChartGaps', () => {
  const minute = 60_000
  const hour = 60 * minute

  it('uses a floor so dense samples still treat multi-hour holes as downtime', () => {
    const stamps = Array.from({ length: 20 }, (_, i) => i * minute)
    expect(chartGapThresholdMs(stamps)).toBe(15 * minute)
  })

  it('keeps a dense live series connected', () => {
    const points = Array.from({ length: 30 }, (_, i) => ({ ts: i * minute, t: String(i), v: i }))
    expect(breakChartGaps(points, 29 * minute).every((p) => p.v != null)).toBe(true)
  })

  it('leaves overnight downtime blank instead of drawing through it', () => {
    const evening = Array.from({ length: 10 }, (_, i) => ({ ts: i * minute, t: 'pm', v: 40 }))
    const morningStart = 8 * hour
    const morning = Array.from({ length: 10 }, (_, i) => ({ ts: morningStart + i * minute, t: 'am', v: 10 }))
    const out = breakChartGaps([...evening, ...morning], morningStart + 9 * minute)
    const hole = out.findIndex((p) => p.v == null)
    expect(hole).toBeGreaterThan(0)
    expect(out[hole - 1]?.v).toBe(40)
    expect(out[hole + 1]?.v).toBe(10)
  })

  it('extends the axis when the host is still off', () => {
    const points = [
      { ts: 0, t: 'a', v: 50 },
      { ts: minute, t: 'b', v: 51 },
    ]
    const now = 4 * hour
    const out = breakChartGaps(points, now)
    expect(out[out.length - 1]).toEqual({ ts: now, t: '', v: null })
  })

  it('breaks a speedtest series across a long host-off gap', () => {
    const rows = [
      { ts: 0, t: 'Fri 7 PM', 'MT-Desktop': 900 },
      { ts: hour, t: 'Fri 8 PM', 'MT-Desktop': 890 },
      { ts: 10 * hour, t: 'Sat 6 AM', 'MT-Desktop': 910 },
    ]
    const out = breakKeyedChartGaps(rows, 10 * hour)
    expect(out.some((row) => row['MT-Desktop'] == null)).toBe(true)
  })
})
