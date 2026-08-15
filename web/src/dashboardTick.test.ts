import { describe, expect, it } from 'vitest'
import { dashboardTickKey } from './dashboardTick'
import type { Dashboard } from './api'

function dash(over: Partial<Dashboard> = {}): Dashboard {
  return {
    generated_at: '2026-01-01T00:00:00Z',
    hosts: [
      {
        id: 'h1',
        hostname: 'box',
        last_seen_at: '2026-01-01T00:00:00Z',
        stale: false,
        latest: { 'cpu.usage_percent': { value: 10, observed_at: '2026-01-01T00:00:00Z' } },
      },
    ],
    pages: [],
    ...over,
  }
}

describe('dashboardTickKey', () => {
  it('ignores generated_at so duplicate SSE/poll snapshots can skip a render', () => {
    const a = dash({ generated_at: '2026-01-01T00:00:01Z' })
    const b = dash({ generated_at: '2026-01-01T00:00:02Z' })
    expect(dashboardTickKey(a)).toBe(dashboardTickKey(b))
  })

  it('changes when a host metric or last_seen updates', () => {
    const a = dash()
    const b = dash({
      hosts: [
        {
          id: 'h1',
          hostname: 'box',
          last_seen_at: '2026-01-01T00:00:30Z',
          stale: false,
          latest: { 'cpu.usage_percent': { value: 11, observed_at: '2026-01-01T00:00:30Z' } },
        },
      ],
    })
    expect(dashboardTickKey(a)).not.toBe(dashboardTickKey(b))
  })
})
