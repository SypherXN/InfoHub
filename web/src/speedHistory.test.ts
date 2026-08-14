import { describe, expect, it } from 'vitest'
import { hostChartColor, mergeSpeedSeries } from './speedHistory'

describe('mergeSpeedSeries', () => {
  it('buckets samples onto the hour and keeps one series per host', () => {
    const rows = mergeSpeedSeries([
      {
        host: 'MT-Desktop',
        samples: [
          { observed_at: '2026-08-13T19:32:00Z', value: 950 },
          { observed_at: '2026-08-13T20:05:00Z', value: 940 },
        ],
      },
      {
        host: 'homebot',
        samples: [{ observed_at: '2026-08-13T19:38:00Z', value: 38 }],
      },
    ])
    expect(rows).toHaveLength(2)
    expect(rows[0]['MT-Desktop']).toBe(950)
    expect(rows[0].homebot).toBe(38)
    expect(rows[1]['MT-Desktop']).toBe(940)
    expect(rows[1].homebot).toBeUndefined()
  })
})

describe('hostChartColor', () => {
  it('cycles a stable palette', () => {
    expect(hostChartColor(0)).toBe('#5b8cff')
    expect(hostChartColor(5)).toBe('#5b8cff')
  })
})
