import { describe, expect, it } from 'vitest'
import { loadStat, swapStat } from './hostPressure'

describe('swapStat', () => {
  it('hides unused or missing swap', () => {
    expect(swapStat(undefined)).toBeNull()
    expect(swapStat({ 'swap.used_percent': { value: 0 }, 'swap.total_bytes': { value: 0 } })).toBeNull()
    expect(
      swapStat({
        'swap.used_percent': { value: 0.4 },
        'swap.total_bytes': { value: 16 * 1024 ** 3 },
        'swap.used_bytes': { value: 64 * 1024 ** 2 },
      }),
    ).toBeNull()
  })

  it('shows swap once it is actually in use', () => {
    const got = swapStat({
      'swap.used_percent': { value: 19.2 },
      'swap.total_bytes': { value: 1024 ** 3 },
      'swap.used_bytes': { value: 0.192 * 1024 ** 3 },
    })
    expect(got?.label).toBe('Swap')
    expect(got?.value).toBe('19%')
    expect(got?.warn).toBe(false)
    expect(got?.detail).toMatch(/MB \/ 1\.0 GB/)
  })

  it('warns when swap is half full', () => {
    expect(
      swapStat({
        'swap.used_percent': { value: 61 },
        'swap.total_bytes': { value: 1024 ** 3 },
        'swap.used_bytes': { value: 0.61 * 1024 ** 3 },
      })?.warn,
    ).toBe(true)
  })
})

describe('loadStat', () => {
  it('hides idle load relative to core count', () => {
    expect(loadStat({ 'cpu.load1': { value: 0.03 }, 'cpu.count': { value: 32 } })).toBeNull()
    expect(loadStat({ 'cpu.load1': { value: 0.4 }, 'cpu.count': { value: 2 } })).toBeNull()
    expect(loadStat({ 'cpu.load1': { value: 0 }, 'cpu.count': { value: 8 } })).toBeNull()
  })

  it('shows load when it is high versus cores', () => {
    const busy = loadStat({ 'cpu.load1': { value: 1.52 }, 'cpu.count': { value: 2 } })
    expect(busy).toEqual({ label: 'Load', value: '1.5 / 2', warn: false })
    const overloaded = loadStat({ 'cpu.load1': { value: 3.2 }, 'cpu.count': { value: 2 } })
    expect(overloaded).toEqual({ label: 'Load', value: '3.2 / 2', warn: true })
  })
})
