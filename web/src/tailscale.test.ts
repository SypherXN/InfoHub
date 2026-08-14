import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import {
  formatLatency,
  formatTraffic,
  keyExpiryInfo,
  mergeTailnetNodes,
  shortTailscaleVersion,
} from './tailscale'

function host(
  hostname: string,
  ts: Record<string, unknown>,
): HostSummary {
  return {
    id: hostname,
    hostname,
    last_seen_at: new Date().toISOString(),
    stale: false,
    latest: { _state: { network: { tailscale: ts } } },
  }
}

describe('mergeTailnetNodes', () => {
  it('dedupes the same client reported by every host', () => {
    const { nodes, online, tailnet } = mergeTailnetNodes([
      host('rusttools-a1', {
        available: true,
        online: true,
        hostname: 'rusttools-a1',
        dns_name: 'rusttools-a1.example.ts.net',
        ipv4: '100.64.1.1',
        tailnet: 'you@example.com',
        peers: [
          { hostname: 'homebot', dns_name: 'homebot.example.ts.net', ipv4: '100.64.1.2', online: true, os: 'linux' },
          { hostname: 'phone', dns_name: 'lenovo-tab-one.example.ts.net', ipv4: '100.64.1.3', online: true, os: 'android' },
        ],
      }),
      host('homebot', {
        available: true,
        online: true,
        hostname: 'homebot',
        dns_name: 'homebot.example.ts.net',
        ipv4: '100.64.1.2',
        tailnet: 'you@example.com',
        peers: [
          { hostname: 'rusttools-a1', dns_name: 'rusttools-a1.example.ts.net', ipv4: '100.64.1.1', online: true, os: 'linux' },
          { hostname: 'phone', dns_name: 'lenovo-tab-one.example.ts.net', ipv4: '100.64.1.3', online: false, os: 'android' },
        ],
      }),
    ])
    expect(tailnet).toBe('you@example.com')
    expect(nodes.map((n) => n.hostname).sort()).toEqual(['homebot', 'phone', 'rusttools-a1'])
    expect(online).toBe(3)
    expect(nodes.find((n) => n.hostname === 'phone')?.online).toBe(true)
    expect(nodes.find((n) => n.hostname === 'homebot')?.infohub).toBe(true)
  })

  it('keeps self version/expiry and prefers higher traffic and lower latency', () => {
    const { nodes } = mergeTailnetNodes([
      host('rusttools-a1', {
        available: true,
        online: true,
        hostname: 'rusttools-a1',
        dns_name: 'rusttools-a1.example.ts.net',
        ipv4: '100.64.1.1',
        version: '1.102.2-t6cac91817-g6ff0ddc72',
        key_expiry: '2027-02-09T02:58:35Z',
        rx_bytes: 5_000_000,
        tx_bytes: 40_000_000,
        peers: [
          {
            hostname: 'homebot',
            dns_name: 'homebot.example.ts.net',
            ipv4: '100.64.1.2',
            online: true,
            os: 'linux',
            key_expiry: '2027-02-09T05:14:23Z',
            rx_bytes: 999_536,
            tx_bytes: 433_856,
            latency_ms: 38,
          },
        ],
      }),
      host('homebot', {
        available: true,
        online: true,
        hostname: 'homebot',
        dns_name: 'homebot.example.ts.net',
        ipv4: '100.64.1.2',
        version: '1.90.0',
        key_expiry: '2027-02-09T05:14:23Z',
        rx_bytes: 9_000,
        tx_bytes: 8_000,
        peers: [
          {
            hostname: 'rusttools-a1',
            dns_name: 'rusttools-a1.example.ts.net',
            ipv4: '100.64.1.1',
            online: true,
            os: 'linux',
            rx_bytes: 10,
            tx_bytes: 20,
            latency_ms: 12,
          },
        ],
      }),
    ])
    const rust = nodes.find((n) => n.hostname === 'rusttools-a1')
    const home = nodes.find((n) => n.hostname === 'homebot')
    expect(rust?.version).toBe('1.102.2-t6cac91817-g6ff0ddc72')
    expect(rust?.key_expiry).toBe('2027-02-09T02:58:35Z')
    expect(rust?.rx_bytes).toBe(5_000_000)
    expect(rust?.tx_bytes).toBe(40_000_000)
    expect(rust?.latency_ms).toBe(12)
    expect(home?.version).toBe('1.90.0')
    expect(home?.rx_bytes).toBe(9_000)
    expect(home?.tx_bytes).toBe(8_000)
    expect(home?.latency_ms).toBe(38)
  })
})

describe('tailscale display helpers', () => {
  it('shortens client versions', () => {
    expect(shortTailscaleVersion('1.102.2-t6cac91817-g6ff0ddc72')).toBe('1.102.2')
    expect(shortTailscaleVersion('')).toBe('')
  })

  it('formats latency and traffic', () => {
    expect(formatLatency(38.2)).toBe('38 ms')
    expect(formatLatency(undefined)).toBe('—')
    expect(formatTraffic(6364300, 40959436)).toMatch(/↓.+↑/)
  })

  it('warns when a key expires soon', () => {
    const now = Date.parse('2026-08-13T00:00:00Z')
    expect(keyExpiryInfo('2026-08-10T00:00:00Z', now)).toEqual({ label: 'expired', warn: true })
    expect(keyExpiryInfo('2026-08-20T00:00:00Z', now)).toEqual({ label: '7d', warn: true })
    expect(keyExpiryInfo('2027-02-09T02:58:35Z', now)?.warn).toBe(false)
    expect(keyExpiryInfo('2027-02-09T02:58:35Z', now)?.label).toMatch(/2027/)
  })
})
