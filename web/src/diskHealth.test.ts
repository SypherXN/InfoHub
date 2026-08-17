import { describe, expect, it } from 'vitest'
import type { HostSummary } from './api'
import { diskHealthBadge, diskHealthVisible, diskIsFailed, diskLine, hostDiskHealth } from './diskHealth'

const host: HostSummary = {
  id: 'd',
  hostname: 'MT-Desktop',
  last_seen_at: new Date().toISOString(),
  stale: false,
  latest: {
    _state: {
      disk_health: {
        ok: true,
        source: 'windows-storage',
        drives: [
          {
            name: 'Samsung SSD 990 PRO 2TB',
            media: 'nvme',
            health: 'healthy',
            smart: 'ok',
            temp_celsius: 42,
            wear_percent: 3,
          },
        ],
      },
    },
  },
}

describe('hostDiskHealth', () => {
  it('reads healthy NVMe wear and temp', () => {
    const info = hostDiskHealth(host)
    expect(diskHealthBadge(info)).toEqual({ label: 'Healthy', tone: 'ok' })
    expect(diskLine(info!.drives![0])).toContain('3% wear')
    expect(diskIsFailed(info!.drives![0])).toBe(false)
  })

  it('flags reallocated sectors as failed', () => {
    const h: HostSummary = {
      ...host,
      latest: {
        _state: {
          disk_health: {
            ok: false,
            drives: [{ name: 'WDC', media: 'hdd', health: 'unhealthy', smart: 'failed', reallocated: 12 }],
          },
        },
      },
    }
    expect(diskHealthBadge(hostDiskHealth(h))).toEqual({ label: 'Failing', tone: 'error' })
  })

  it('hides virtio disks with no SMART data', () => {
    const h: HostSummary = {
      ...host,
      latest: {
        _state: {
          disk_health: {
            ok: true,
            drives: [{ name: 'vda', model: 'vda', media: 'unknown', health: 'unknown', smart: 'unavailable' }],
          },
        },
      },
    }
    expect(diskHealthVisible(hostDiskHealth(h))).toBe(false)
  })
})
