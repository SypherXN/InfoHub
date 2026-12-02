import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import { collectAttention } from './attention'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

function view(
  data: Record<string, unknown>,
  over: { quality?: string; stale?: boolean; error?: string } = {},
) {
  return {
    schema_version: 1,
    quality: over.quality || 'ok',
    observed_at: new Date().toISOString(),
    stale: over.stale ?? false,
    error: over.error,
    data,
  }
}

describe('collectAttention', () => {
  it('returns nothing when hosts are healthy', () => {
    expect(
      collectAttention([
        host({
          id: 'h',
          hostname: 'homebot',
          latest: { 'disk.used_percent': { value: 40 } },
        }),
      ]),
    ).toEqual([])
  })

  it('flags stale hosts, full disks, down services, and reboot', () => {
    const items = collectAttention([
      host({
        id: 'h',
        hostname: 'homebot',
        stale: true,
        last_seen_at: new Date(Date.now() - 3 * 3600_000).toISOString(),
        latest: {
          'disk.used_percent': { value: 94 },
          _state: {
            services: {
              pending_reboot: true,
              units: [{ name: 'HomeBot Discord + API', ok: false }],
            },
          },
        },
      }),
    ])
    expect(items.map((i) => i.title)).toEqual(
      expect.arrayContaining([
        'homebot is stale',
        'homebot disk 94%',
        'homebot: HomeBot Discord + API down',
        'homebot reboot pending',
      ]),
    )
    expect(items.find((i) => i.title.includes('stale'))?.tone).toBe('error')
  })

  it('skips meal nags and weather, but surfaces HomeBot buy and backup problems', () => {
    const items = collectAttention([
      host({
        id: 'h',
        hostname: 'homebot',
        modules: [
          { id: 'homebot', enabled: true },
          { id: 'weather', enabled: true },
        ],
        module_data: {
          weather: view({ alerts: [{ event: 'Heat Advisory', severity: 'Severe' }] }),
          homebot: view({
            attention: ['2 stale buy items', 'no meals planned today', 'Google Calendar sync error'],
            backup: { found: true, stale: true, newest_at: new Date(Date.now() - 12 * 86400_000).toISOString() },
          }),
        },
      }),
    ])
    const titles = items.map((i) => i.title)
    expect(titles.some((t) => t.includes('stale buy'))).toBe(true)
    expect(titles.some((t) => t.includes('Google Calendar'))).toBe(true)
    expect(titles.some((t) => t.includes('backup'))).toBe(true)
    expect(titles.some((t) => /meal/i.test(t))).toBe(false)
    expect(titles.some((t) => /Heat Advisory/i.test(t))).toBe(false)
    expect(items.find((i) => i.title.includes('Google Calendar'))?.tone).toBe('error')
  })

  it('ignores disabled modules and leftover data', () => {
    expect(
      collectAttention([
        host({
          id: 'h',
          hostname: 'homebot',
          modules: [{ id: 'mtalab', enabled: false }],
          module_data: {
            mtalab: view({ mobile: { kill_switch: true } }),
          },
        }),
      ]),
    ).toEqual([])
  })

  it('flags MTA kill switch, failed run, and missing backups', () => {
    const items = collectAttention([
      host({
        id: 'h',
        hostname: 'homebot',
        modules: [{ id: 'mtalab', enabled: true }],
        module_data: {
          mtalab: view({
            mobile: { kill_switch: true, last_run_status: 'failed', open_alerts: 0, budget_ok: true },
            intervention: { intervention_required: true },
            backup: { found: false, stale: true, error: 'no backups' },
          }),
        },
      }),
    ])
    const titles = items.map((i) => i.title)
    expect(titles).toEqual(
      expect.arrayContaining([
        'homebot: MTA kill switch armed',
        'homebot: MTA last run failed',
        'MTA Lab on homebot: no backup',
      ]),
    )
    expect(titles.some((t) => t.includes('intervention'))).toBe(false)
  })

  it('ignores RustTools backup fields', () => {
    expect(
      collectAttention([
        host({
          id: 'rt',
          hostname: 'rusttools-a1',
          modules: [{ id: 'rusttools', enabled: true }],
          module_data: {
            rusttools: view({ backup: { found: false, stale: true, error: 'no backups' } }),
          },
        }),
      ]),
    ).toEqual([])
  })

  it('flags expired FCM and a recent smart alarm', () => {
    const titles = collectAttention([
      host({
        id: 'rt',
        hostname: 'rusttools-a1',
        modules: [{ id: 'rusttools', enabled: true }],
        module_data: {
          rusttools: view({
            health: { fcm: { configured: true, expired: true, warning: true, label: 'Chow FCM' } },
            recent_alarms: [{ id: 'a1', name: 'Base Alarm', last_triggered_at: new Date().toISOString() }],
          }),
        },
      }),
    ]).map((i) => i.title)
    expect(titles).toEqual(['rusttools-a1: Rust+ FCM expired', 'rusttools-a1: Base Alarm triggered'])
  })

  it('flags EFT Tools being down or TLS expiring', () => {
    expect(
      collectAttention([
        host({
          id: 'rt',
          hostname: 'rusttools-a1',
          modules: [{ id: 'efttools', enabled: true }],
          module_data: {
            efttools: view({ health: { ok: false } }, { quality: 'error', error: 'local http down' }),
          },
        }),
      ]).map((i) => i.title),
    ).toEqual(['EFT Tools on rusttools-a1: error'])
    expect(
      collectAttention([
        host({
          id: 'rt',
          hostname: 'rusttools-a1',
          modules: [{ id: 'efttools', enabled: true }],
          module_data: {
            efttools: view({ tls: { warning: true, expired: false, days_left: 9 } }),
          },
        }),
      ]).map((i) => i.title),
    ).toEqual(['rusttools-a1: EFT Tools TLS expires in 9d'])
  })

  it('flags a missing or stale InfoHub database backup', () => {
    const rt = host({ id: 'rt', hostname: 'rusttools-a1' })
    expect(collectAttention([rt], { found: false, stale: true }).map((i) => i.title)).toEqual([
      'InfoHub: no database backup',
    ])
    const stale = collectAttention([rt], {
      found: true,
      stale: true,
      newest_at: new Date(Date.now() - 2 * 86400_000).toISOString(),
    })
    expect(stale[0]?.title).toMatch(/InfoHub: backup /)
    expect(stale[0]?.hostId).toBe('rt')
    expect(collectAttention([rt], { found: true, stale: false, newest_at: new Date().toISOString() })).toEqual([])
  })

  it('flags recent local and public IP changes', () => {
    const items = collectAttention([
      host({
        id: 'h',
        hostname: 'homebot',
        latest: {
          _state: {
            network: {
              local_ipv4: '192.168.1.11',
              public_ip: '198.51.100.2',
              ip_changes: {
                local_ipv4: {
                  previous: '192.168.1.10',
                  current: '192.168.1.11',
                  changed_at: new Date().toISOString(),
                },
                public_ip: {
                  previous: '203.0.113.8',
                  current: '198.51.100.2',
                  changed_at: new Date(Date.now() - 3 * 86400_000).toISOString(),
                },
              },
            },
          },
        },
      }),
    ])
    expect(items.map((i) => i.title)).toEqual(['homebot local IP changed'])
    expect(items[0]?.detail).toBe('192.168.1.10 → 192.168.1.11')
  })

  it('does not warn when HomeBot backup is fresh, including via Drive', () => {
    expect(
      collectAttention([
        host({
          id: 'h',
          hostname: 'homebot',
          modules: [{ id: 'homebot', enabled: true }],
          module_data: {
            homebot: view({
              backup: {
                found: true,
                stale: false,
                newest_at: new Date().toISOString(),
                gdrive: { ok: true, last_success_at: new Date().toISOString() },
              },
            }),
          },
        }),
      ]),
    ).toEqual([])
  })

  it('flags OCI billed spend, stopped instances, and cap breaches', () => {
    const items = collectAttention([
      host({
        id: 'rt',
        hostname: 'rusttools-a1',
        modules: [{ id: 'oci', enabled: true }],
        module_data: {
          oci: view({
            staying_free: false,
            payg: true,
            cost: { month_usd: 1.25, billed: true },
            paid_shapes: [],
            caps: {
              ok: false,
              breaches: [{ id: 'a1_ocpu', label: 'Ampere OCPU', used: 4, cap: 2 }],
            },
            instances: [
              { name: 'homebot', state: 'STOPPED', reclaim: { risk: 'stopped' } },
              {
                name: 'rusttools-a1',
                state: 'RUNNING',
                reclaim: { risk: 'likely', payg_exempt: true },
              },
            ],
          }),
        },
      }),
    ])
    const titles = items.map((i) => i.title)
    expect(titles).toEqual(
      expect.arrayContaining([
        'OCI billed $1.25 this month',
        'OCI homebot stopped',
        'OCI over cap: Ampere OCPU 4/2',
      ]),
    )
    expect(titles.some((t) => t.includes('reclaim'))).toBe(false)
    expect(items.find((i) => i.title.includes('billed'))?.tone).toBe('error')
  })

  it('flags idle reclaim only on Always Free tenancies', () => {
    const items = collectAttention([
      host({
        id: 'rt',
        hostname: 'rusttools-a1',
        modules: [{ id: 'oci', enabled: true }],
        module_data: {
          oci: view({
            payg: false,
            instances: [
              {
                name: 'rusttools-a1',
                state: 'RUNNING',
                reclaim: { risk: 'likely', payg_exempt: false },
              },
            ],
          }),
        },
      }),
    ])
    expect(items.map((i) => i.title)).toContain('OCI rusttools-a1 reclaim likely')
  })

  it('flags a UPS on battery from the PowerPanel module', () => {
    const items = collectAttention([
      host({
        id: 'desk',
        hostname: 'MT-Desktop',
        modules: [{ id: 'cyberpower', enabled: true }],
        module_data: {
          cyberpower: view({
            source: 'powerpanel',
            status: { on_battery: true, on_line: false },
            battery: { runtime_minutes: 25 },
          }),
        },
      }),
    ])
    expect(items.map((i) => i.title)).toContain('MT-Desktop: UPS on battery')
    expect(items.find((i) => i.title.includes('UPS on battery'))?.detail).toBe('25m remaining')
    expect(items.find((i) => i.title.includes('UPS on battery'))?.tone).toBe('error')
  })

  it('flags failing SMART and an expiring TLS cert', () => {
    const items = collectAttention([
      host({
        id: 'desk',
        hostname: 'MT-Desktop',
        latest: {
          _state: {
            disk_health: {
              ok: false,
              drives: [
                { name: 'WDC', model: 'WDC HDD', health: 'unhealthy', smart: 'failed', reallocated: 4 },
              ],
            },
            certs: {
              items: [{ name: 'webmin', port: 10000, days_left: 12, expired: false, warning: true }],
            },
          },
        },
      }),
    ])
    const titles = items.map((i) => i.title)
    expect(titles).toEqual(
      expect.arrayContaining(['MT-Desktop: WDC HDD failing', 'MT-Desktop: webmin expires in 12d']),
    )
  })

  it('flags Windows updates and a Tailscale key nearing expiry', () => {
    const items = collectAttention([
      host({
        id: 'desk',
        hostname: 'MT-Desktop',
        latest: {
          _state: {
            services: { pending_updates: 3, pending_reboot: false, units: [] },
            network: {
              tailscale: {
                available: true,
                online: true,
                key_expiry: new Date(Date.now() + 7 * 86400_000 + 3600_000).toISOString(),
              },
            },
          },
        },
      }),
    ])
    const titles = items.map((i) => i.title)
    expect(titles).toEqual(
      expect.arrayContaining(['MT-Desktop: 3 Windows updates', 'MT-Desktop: Tailscale key expires in 7d']),
    )
  })

  it('ignores leftover OCI data when the module is disabled', () => {
    expect(
      collectAttention([
        host({
          id: 'rt',
          hostname: 'rusttools-a1',
          modules: [{ id: 'oci', enabled: false }],
          module_data: {
            oci: view({ cost: { month_usd: 9, billed: true } }),
          },
        }),
      ]),
    ).toEqual([])
  })

  it('flags Desk listen leaks and stopped remote desktop, but not offline NInfer', () => {
    const items = collectAttention([
      host({
        id: 'd',
        hostname: 'MT-Desktop',
        modules: [{ id: 'desk', enabled: true }],
        module_data: {
          desk: view({
            opencode: { up: true, listen: 'leak' },
            openchamber: { up: true, listen: 'loopback' },
            ninfer: { up: false, http: false, loaded: false, listen: null },
            chrome_remote_desktop: { installed: true, state: 'stopped' },
          }),
        },
      }),
    ])
    const titles = items.map((i) => i.title)
    expect(titles).toEqual([
      'MT-Desktop: OpenCode listening off loopback',
      'MT-Desktop: Chrome Remote Desktop stopped',
    ])
    expect(items.find((i) => i.title.includes('listening off loopback'))?.tone).toBe('error')
  })

  it('suppresses only explicitly allowed OpenChamber leaks', () => {
    const titles = (allowed: unknown, otherLeak = false) => collectAttention([
      host({
        id: 'd',
        hostname: 'MT-Desktop',
        modules: [{ id: 'desk', enabled: true }],
        module_data: {
          desk: view({
            openchamber: { listen: 'leak', network_access_allowed: allowed },
            opencode: { listen: otherLeak ? 'leak' : 'loopback' },
            ninfer: { listen: otherLeak ? 'leak' : 'loopback' },
          }),
        },
      }),
    ]).map((item) => item.title)

    for (const value of [undefined, false, 'true']) {
      expect(titles(value)).toEqual(['MT-Desktop: OpenChamber listening off loopback'])
    }
    expect(titles(true)).toEqual([])
    expect(titles(true, true)).toEqual(['MT-Desktop: OpenCode, NInfer listening off loopback'])
  })

  it('flags Kestrel listen leaks, but not offline NInfer while OpenCode is open', () => {
    expect(
      collectAttention([
        host({
          id: 'd',
          hostname: 'MT-Desktop',
          modules: [{ id: 'kestrel', enabled: true }],
          module_data: {
            kestrel: view({ ninfer_up: true, shim_up: true, listen_class: 'leak', listen_addr: '0.0.0.0:8080' }),
          },
        }),
      ]).map((i) => i.title),
    ).toEqual(['MT-Desktop: NInfer listening off loopback'])
    const warn = collectAttention([
      host({
        id: 'd',
        hostname: 'MT-Desktop',
        modules: [{ id: 'kestrel', enabled: true }],
        module_data: {
          kestrel: view({ ninfer_up: false, opencode_up: true, listen_class: null }),
        },
      }),
    ])
    expect(warn).toEqual([])
  })

  it('caps the list and puts errors first', () => {
    const items = collectAttention([
      host({
        id: 'a',
        hostname: 'rusttools-a1',
        stale: true,
        latest: { 'disk.used_percent': { value: 91 } },
        modules: [{ id: 'rusttools', enabled: true }],
        module_data: {
          rusttools: view({ backup: { found: false, stale: true } }, { quality: 'error', error: 'db missing' }),
        },
      }),
      host({
        id: 'b',
        hostname: 'homebot',
        stale: true,
        latest: { 'disk.used_percent': { value: 99 } },
        modules: [{ id: 'homebot', enabled: true }],
        module_data: {
          homebot: view({
            attention: ['1 stale buy items', '2 envelope warnings'],
            backup: { found: false, stale: true },
          }),
        },
      }),
    ])
    expect(items.length).toBe(8)
    const firstWarn = items.findIndex((i) => i.tone === 'warn')
    if (firstWarn >= 0) {
      expect(items.slice(0, firstWarn).every((i) => i.tone === 'error')).toBe(true)
    }
  })
})
