import { describe, expect, it, vi, afterEach } from 'vitest'
import { hostIPChanges, ipChangeIsRecent, ipChangeLine } from './ipChange'
import type { HostSummary } from './api'

afterEach(() => {
  vi.useRealTimers()
})

const host: HostSummary = {
  id: 'h',
  hostname: 'homebot',
  last_seen_at: new Date().toISOString(),
  stale: false,
  latest: {
    _state: {
      network: {
        local_ipv4: '192.168.1.11',
        public_ip: '198.51.100.2',
        ip_changes: {
          local_ipv4: { previous: '192.168.1.10', current: '192.168.1.11', changed_at: '2026-08-13T20:00:00Z' },
          public_ip: { previous: '203.0.113.8', current: '198.51.100.2', changed_at: '2026-08-12T12:00:00Z' },
        },
      },
    },
  },
}

describe('hostIPChanges', () => {
  it('reads local and public change records', () => {
    expect(hostIPChanges(host).local?.previous).toBe('192.168.1.10')
    expect(hostIPChanges(host).public?.current).toBe('198.51.100.2')
  })

  it('treats a change as recent for 24 hours', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-13T21:00:00Z'))
    expect(ipChangeIsRecent(hostIPChanges(host).local)).toBe(true)
    expect(ipChangeIsRecent(hostIPChanges(host).public)).toBe(false)
    expect(ipChangeLine('Local', hostIPChanges(host).local)).toBe('Local was 192.168.1.10 · 1h ago')
  })
})
