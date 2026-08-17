import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import { failedServiceNames, hostServices, servicesBadge, servicesVisible } from './services'

const host: HostSummary = {
  id: 'h',
  hostname: 'homebot',
  last_seen_at: new Date().toISOString(),
  stale: false,
  latest: {
    _state: {
      services: {
        ok: false,
        failed_count: 1,
        watched_count: 3,
        pending_reboot: false,
        units: [
          { id: 'homebot', name: 'HomeBot Discord + API', kind: 'systemd', ok: true },
          { id: 'mta-lab-api', name: 'MTA-Lab API', kind: 'systemd', ok: false, state: 'failed' },
        ],
      },
    },
  },
}

describe('hostServices', () => {
  it('reads failed units and badge copy', () => {
    const info = hostServices(host)
    expect(servicesBadge(info)).toEqual({ label: '1 down', tone: 'error' })
    expect(failedServiceNames(info)).toEqual(['MTA-Lab API'])
  })

  it('prefers reboot pending', () => {
    const h: HostSummary = {
      ...host,
      latest: { _state: { services: { ok: false, pending_reboot: true, units: [] } } },
    }
    expect(servicesVisible(hostServices(h))).toBe(true)
    expect(servicesBadge(hostServices(h))).toEqual({ label: 'Reboot pending', tone: 'warn' })
  })

  it('hides empty services with no units and no reboot', () => {
    const h: HostSummary = {
      ...host,
      latest: { _state: { services: { ok: true, failed_count: 0, watched_count: 0, pending_reboot: false, units: [] } } },
    }
    expect(servicesVisible(hostServices(h))).toBe(false)
    expect(servicesBadge(hostServices(h))).toBeNull()
  })

  it('shows pending Windows updates', () => {
    const h: HostSummary = {
      ...host,
      latest: { _state: { services: { ok: true, pending_reboot: false, pending_updates: 3, units: [] } } },
    }
    expect(servicesVisible(hostServices(h))).toBe(true)
    expect(servicesBadge(hostServices(h))).toEqual({ label: '3 updates', tone: 'warn' })
  })
})
