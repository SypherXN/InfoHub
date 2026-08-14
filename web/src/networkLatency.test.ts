import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import { formatLatencyMs, hostLatency, latencyTargetLine } from './networkLatency'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

const probes = {
  ok_count: 3,
  fail_count: 0,
  avg_latency_ms: 18.4,
  max_latency_ms: 24,
  targets: [
    { name: 'Cloudflare DNS', type: 'tcp', target: '1.1.1.1:443', ok: true, latency_ms: 12 },
    { name: 'Google DNS', type: 'tcp', target: '8.8.8.8:53', ok: true, latency_ms: 8 },
    { name: 'Cloudflare', type: 'http', target: 'https://www.cloudflare.com/cdn-cgi/trace', ok: true, latency_ms: 24 },
  ],
}

describe('hostLatency', () => {
  it('reads WAN probes from agent network state', () => {
    const h = host({
      id: 'h',
      hostname: 'box',
      latest: { _state: { network: { latency: probes } } },
    })
    expect(hostLatency(h)?.avg_latency_ms).toBe(18.4)
    expect(formatLatencyMs(hostLatency(h)?.avg_latency_ms)).toBe('18 ms')
    expect(latencyTargetLine(hostLatency(h)!)).toContain('Cloudflare DNS 12 ms')
  })

  it('returns null when the agent has not reported probes', () => {
    expect(hostLatency(host({ id: 'h', hostname: 'box' }))).toBeNull()
  })
})
