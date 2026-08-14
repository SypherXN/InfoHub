import { describe, expect, it } from 'vitest'
import { mergeOciData, ociBadge, type OciData } from './oci'

function part(over: Partial<OciData> & Pick<OciData, 'instances'>): OciData {
  return {
    approximate: true,
    payg: true,
    caps: {
      ok: true,
      a1_ocpu: { used: 0, cap: 2 },
      a1_gb: { used: 0, cap: 12 },
      e2_micro: { used: 0, cap: 2 },
      block_gb: { used: 47, cap: 200 },
      volume_backups: { used: 0, cap: 5 },
    },
    ...over,
  }
}

describe('mergeOciData', () => {
  it('sums Ampere and E2 micros across hosts', () => {
    const merged = mergeOciData([
      part({
        instances: [
          {
            name: 'rusttools-a1',
            shape: 'VM.Standard.A1.Flex',
            ocpus: 2,
            memory_gb: 12,
            always_free_shape: true,
            reclaim: { risk: 'low' },
          },
        ],
        caps: { block_gb: { used: 46.6, cap: 200 } },
      }),
      part({
        instances: [
          {
            name: 'homebot',
            shape: 'VM.Standard.E2.1.Micro',
            ocpus: 1,
            memory_gb: 1,
            always_free_shape: true,
            reclaim: { risk: 'possible' },
          },
        ],
        caps: { block_gb: { used: 47, cap: 200 } },
      }),
    ])
    expect(merged.caps?.a1_ocpu?.used).toBe(2)
    expect(merged.caps?.e2_micro?.used).toBe(1)
    expect(merged.caps?.block_gb?.used).toBeCloseTo(93.6)
    expect(merged.caps?.ok).toBe(true)
    expect(merged.staying_free).toBe(true)
    expect(merged.reclaim?.worst).toBe('possible')
    expect(ociBadge(merged, 'ok').label).toBe('Approx')
  })
})
