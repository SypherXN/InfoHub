import { describe, expect, it } from 'vitest'
import { registeredPageIds, resolvePage } from './registry'

describe('module page registry', () => {
  it('registers core, fixture, and project modules', () => {
    const ids = registeredPageIds()
    expect(ids).toContain('overview')
    expect(ids).toContain('tailscale')
    expect(ids).toContain('system')
    expect(ids).toContain('settings')
    expect(ids).toContain('fixture')
    expect(ids).toContain('rusttools')
    expect(ids).toContain('efttools')
    expect(ids).toContain('homebot')
    expect(ids).toContain('amp')
    expect(ids).toContain('playit')
    expect(ids).toContain('mtalab')
    expect(ids).toContain('cyberpower')
    expect(ids).toContain('weather')
    expect(ids).toContain('commute')
    expect(ids).toContain('speedtest')
    expect(ids).toContain('amp-playit')
    expect(ids).toContain('oci')
    expect(ids).toContain('kestrel')
    expect(ids).toContain('desk')
    expect(ids).toContain('minecraft')
    expect(ids).toContain('aiusage')
    expect(ids).toContain('hermes')
  })

  it('falls back to unsupported for unknown ids', () => {
    const page = resolvePage('not_a_real_module')
    expect(page.uiPageId).toBe('not_a_real_module')
    expect(page.title).toBe('Unsupported')
  })
})
