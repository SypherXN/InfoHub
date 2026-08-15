import { describe, expect, it } from 'vitest'
import { downsampleHistory } from './historySamples'

describe('downsampleHistory', () => {
  it('keeps short series intact and steps longer ones', () => {
    const samples = Array.from({ length: 10 }, (_, i) => ({
      observed_at: `t${i}`,
      value: i,
    }))
    expect(downsampleHistory(samples, 20)).toEqual(samples)
    expect(downsampleHistory(samples, 5).map((s) => s.value)).toEqual([0, 2, 4, 6, 8])
  })
})
