import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import { buildNavPages, hostInnerTabs } from './nav'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

describe('buildNavPages', () => {
  it('is overview, tailscale, then each host, then settings', () => {
    const pages = buildNavPages([
      host({ id: 'b', hostname: 'homebot' }),
      host({ id: 'a', hostname: 'MT-Desktop' }),
    ])
    expect(pages.map((p) => p.id)).toEqual(['overview', 'tailscale', 'host:b', 'host:a', 'settings'])
    expect(pages[2]).toMatchObject({ kind: 'host', title: 'homebot', host_id: 'b', ui_page_id: 'host' })
  })

  it('inserts an OCI core tab when the module is enabled', () => {
    const pages = buildNavPages([
      host({
        id: 'rt',
        hostname: 'rusttools-a1',
        modules: [{ id: 'oci', enabled: true }],
      }),
      host({ id: 'd', hostname: 'MT-Desktop' }),
    ])
    expect(pages.map((p) => p.id)).toEqual(['overview', 'tailscale', 'oci', 'host:rt', 'host:d', 'settings'])
    expect(pages[2]).toMatchObject({ kind: 'core', title: 'OCI', ui_page_id: 'oci' })
  })
})

describe('hostInnerTabs', () => {
  it('always starts with System', () => {
    expect(hostInnerTabs(host({ id: 'h', hostname: 'x' })).map((t) => t.id)).toEqual(['system'])
  })

  it('embeds speedtest on System and weather on Overview; OCI is a core tab', () => {
    const tabs = hostInnerTabs(
      host({
        id: 'h',
        hostname: 'box',
        modules: [
          { id: 'speedtest', enabled: true },
          { id: 'weather', enabled: true },
          { id: 'commute', enabled: true },
          { id: 'oci', enabled: true },
        ],
      }),
    )
    expect(tabs.map((t) => t.title)).toEqual(['System'])
  })

  it('adds enabled modules as inner tabs, plus Game Access when amp and playit are both on', () => {
    const tabs = hostInnerTabs(
      host({
        id: 'h',
        hostname: 'games',
        modules: [
          { id: 'playit', enabled: true },
          { id: 'amp', enabled: true },
        ],
      }),
    )
    expect(tabs.map((t) => t.title)).toEqual(['System', 'AMP', 'playit.gg', 'Game Access'])
  })

  it('titles the EFT Tools inner tab', () => {
    const tabs = hostInnerTabs(
      host({
        id: 'rt',
        hostname: 'rusttools-a1',
        modules: [{ id: 'efttools', enabled: true }, { id: 'rusttools', enabled: true }],
      }),
    )
    expect(tabs.map((t) => t.title)).toEqual(['System', 'EFT Tools', 'RustTools'])
  })

  it('titles the Desk inner tab', () => {
    const tabs = hostInnerTabs(
      host({
        id: 'd',
        hostname: 'MT-Desktop',
        modules: [{ id: 'desk', enabled: true }],
      }),
    )
    expect(tabs.map((t) => t.title)).toEqual(['System', 'Desk'])
  })

  it('titles the Kestrel inner tab', () => {
    const tabs = hostInnerTabs(
      host({
        id: 'd',
        hostname: 'MT-Desktop',
        modules: [{ id: 'kestrel', enabled: true }],
      }),
    )
    expect(tabs.map((t) => t.title)).toEqual(['System', 'Kestrel'])
  })
})
