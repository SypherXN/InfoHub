import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import { expiryBadge, expiryLine, hostExpiry } from './expiry'

describe('hostExpiry', () => {
  it('merges TLS certs with Rust+ FCM on the same host', () => {
    const host: HostSummary = {
      id: 'rt',
      hostname: 'rusttools-a1',
      last_seen_at: new Date().toISOString(),
      stale: false,
      modules: [{ id: 'rusttools', enabled: true }],
      latest: {
        _state: {
          certs: {
            min_days: 40,
            items: [
              {
                name: 'rusttools-a1.example.ts.net',
                port: 8443,
                not_after: '2026-09-25T00:00:00Z',
                days_left: 40,
                expired: false,
                warning: false,
              },
            ],
          },
        },
      },
      module_data: {
        rusttools: {
          schema_version: 1,
          quality: 'ok',
          observed_at: new Date().toISOString(),
          stale: false,
          data: {
            health: {
              fcm: {
                configured: true,
                expired: false,
                warning: true,
                days_remaining: 12,
                label: 'Rust+ FCM',
                expires_at: '2026-08-28T00:00:00Z',
              },
            },
          },
        },
      },
    }
    const items = hostExpiry(host)
    expect(items.map((i) => i.name)).toEqual(['rusttools-a1.example.ts.net', 'Rust+ FCM'])
    expect(expiryBadge(items)).toEqual({ label: 'Soon', tone: 'warn' })
    expect(expiryLine(items[1])).toBe('12d left')
  })

  it('treats expired certs as error', () => {
    const host: HostSummary = {
      id: 'm',
      hostname: 'mgt-server',
      last_seen_at: new Date().toISOString(),
      stale: false,
      latest: {
        _state: {
          certs: {
            items: [{ name: 'webmin', port: 10000, days_left: 0, expired: true, warning: true }],
          },
        },
      },
    }
    const items = hostExpiry(host)
    expect(expiryBadge(items)?.tone).toBe('error')
    expect(expiryLine(items[0])).toBe('expired')
  })

  it('includes a Tailscale node key on the expiry list', () => {
    const host: HostSummary = {
      id: 'd',
      hostname: 'MT-Desktop',
      last_seen_at: new Date().toISOString(),
      stale: false,
      latest: {
        _state: {
          network: {
            tailscale: {
              available: true,
              online: true,
              key_expiry: new Date(Date.now() + 10 * 86400_000 + 3600_000).toISOString(),
            },
          },
        },
      },
    }
    const items = hostExpiry(host)
    const ts = items.find((i) => i.id === 'token:tailscale')
    expect(ts?.name).toBe('Tailscale key')
    expect(ts?.warning).toBe(true)
    expect(ts?.days_left).toBe(10)
    expect(expiryBadge(items)?.tone).toBe('warn')
  })
})
