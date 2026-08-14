import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ChartSyncGroup, useSyncedChartProps } from './SyncedCharts'

function Probe() {
  const props = useSyncedChartProps()
  return <div data-testid="sync">{props.syncId || 'none'}</div>
}

describe('ChartSyncGroup', () => {
  it('keeps the same sync id when pressing inside the group', () => {
    render(
      <ChartSyncGroup id="perf">
        <button type="button">inside</button>
        <Probe />
      </ChartSyncGroup>,
    )
    const first = screen.getByTestId('sync').textContent
    fireEvent.pointerDown(screen.getByText('inside'))
    expect(screen.getByTestId('sync').textContent).toBe(first)
  })

  it('resets the sync id when pressing outside the group', () => {
    render(
      <>
        <ChartSyncGroup id="perf">
          <Probe />
        </ChartSyncGroup>
        <button type="button">outside</button>
      </>,
    )
    const first = screen.getByTestId('sync').textContent
    fireEvent.pointerDown(screen.getByText('outside'))
    expect(screen.getByTestId('sync').textContent).not.toBe(first)
  })

  it('does not share sync ids across independent groups', () => {
    render(
      <>
        <ChartSyncGroup id="perf">
          <Probe />
        </ChartSyncGroup>
        <ChartSyncGroup id="speed">
          <div data-testid="speed">
            <Probe />
          </div>
        </ChartSyncGroup>
      </>,
    )
    const ids = screen.getAllByTestId('sync').map((el) => el.textContent)
    expect(ids[0]).not.toBe(ids[1])
    expect(ids[0]).toMatch(/^perf:/)
    expect(ids[1]).toMatch(/^speed:/)
  })

  it('resets one group when pressing inside a different group', () => {
    render(
      <>
        <ChartSyncGroup id="perf">
          <Probe />
        </ChartSyncGroup>
        <ChartSyncGroup id="speed">
          <button type="button">speed inside</button>
          <Probe />
        </ChartSyncGroup>
      </>,
    )
    const before = screen.getAllByTestId('sync').map((el) => el.textContent)
    fireEvent.pointerDown(screen.getByText('speed inside'))
    const after = screen.getAllByTestId('sync').map((el) => el.textContent)
    expect(after[0]).not.toBe(before[0])
    expect(after[1]).toBe(before[1])
  })
})
