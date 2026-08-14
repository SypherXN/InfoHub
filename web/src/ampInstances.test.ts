import { describe, expect, it } from 'vitest'
import { formatAmpMemory, isAmpController, gameInstances, isMinecraftModule, sortActiveFirst } from './ampInstances'
import { formatBytes } from './format'

describe('isAmpController', () => {
  it('treats ADS module as the controller', () => {
    expect(isAmpController({ module: 'ADS', name: 'ADS01', friendly_name: 'ADS01' })).toBe(true)
    expect(isAmpController({ module: 'ads', name: 'controller' })).toBe(true)
  })

  it('treats ADS01-style names as the controller', () => {
    expect(isAmpController({ name: 'ADS01' })).toBe(true)
    expect(isAmpController({ friendly_name: 'ADS' })).toBe(true)
  })

  it('keeps game instances', () => {
    expect(isAmpController({ module: 'GenericModule', name: 'PalWorld01', friendly_name: 'PalWorld' })).toBe(false)
    expect(isAmpController({ module: 'Minecraft', name: 'Meatballcraft01' })).toBe(false)
  })
})

describe('gameInstances', () => {
  it('drops the controller', () => {
    const games = gameInstances([
      { module: 'ADS', name: 'ADS01', friendly_name: 'ADS01' },
      { module: 'GenericModule', name: 'PalWorld01', friendly_name: 'PalWorld' },
    ])
    expect(games.map((g) => g.friendly_name)).toEqual(['PalWorld'])
  })
})

describe('sortActiveFirst', () => {
  it('puts running instances ahead of stopped ones', () => {
    const sorted = sortActiveFirst([
      { friendly_name: 'Meatballcraft', running: false, state: 'Stopped' },
      { friendly_name: 'PalWorld', running: true, state: 'Ready' },
      { friendly_name: 'AbioticFactor', running: false, state: 'Undefined' },
      { friendly_name: 'Satisfactory', running: true, state: 'Stopped' },
    ])
    expect(sorted.map((g) => g.friendly_name)).toEqual([
      'PalWorld',
      'Satisfactory',
      'AbioticFactor',
      'Meatballcraft',
    ])
  })
})

describe('minecraft helpers', () => {
  it('detects minecraft modules', () => {
    expect(isMinecraftModule({ module: 'Minecraft' })).toBe(true)
    expect(isMinecraftModule({ module: 'GenericModule', module_display: 'Palworld' })).toBe(false)
  })

  it('formats AMP memory from MiB', () => {
    expect(formatAmpMemory(1217, 15865, formatBytes)).toBe('1.2 GB / 15.5 GB')
    expect(formatAmpMemory(null, 15865, formatBytes)).toBe('—')
  })
})
