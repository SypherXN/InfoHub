import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import SystemPage from './SystemPage'
import type { ModulePageProps } from './registry'
import type { HostSummary } from '../api'

const host: HostSummary = {
  id: 'desktop',
  hostname: 'MT-Desktop',
  last_seen_at: new Date().toISOString(),
  stale: false,
  latest: {
    'cpu.usage_percent': { value: 12 },
    'mem.used_percent': { value: 40 },
    'disk.used_percent': { value: 55 },
    _state: {
      network: {
        local_ipv4: '192.168.1.10',
        public_ip: '203.0.113.8',
        latency: {
          ok_count: 3,
          fail_count: 0,
          avg_latency_ms: 14.2,
          max_latency_ms: 22,
          targets: [
            { name: 'Cloudflare DNS', ok: true, latency_ms: 11 },
            { name: 'Google DNS', ok: true, latency_ms: 9 },
            { name: 'Cloudflare', ok: true, latency_ms: 22 },
          ],
        },
      },
    },
  },
}

function props(h: HostSummary = host): ModulePageProps {
  return {
    dashboard: { generated_at: new Date().toISOString(), hosts: [h], pages: [] },
    hosts: [h],
    selectedHostId: h.id,
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('SystemPage network latency', () => {
  beforeEach(() => {
    localStorage.setItem('infohub_token', 'kiosk')
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ host_id: 'desktop', metric: 'x', samples: [] })))
  })

  it('shows WAN probes inside Network, not as a Latency page', () => {
    render(<SystemPage {...props()} />)
    expect(screen.getByRole('heading', { name: 'System' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Latency' })).not.toBeInTheDocument()
    expect(screen.getByText('Network')).toBeInTheDocument()
    expect(screen.getByText('14 ms')).toBeInTheDocument()
    expect(screen.getByText(/Cloudflare DNS 11 ms/)).toBeInTheDocument()
    const network = screen.getByText('Network')
    const probes = screen.getByText(/Cloudflare DNS 11 ms/)
    expect(network.compareDocumentPosition(probes) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows systemd/docker units on System', () => {
    const withSvc: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        _state: {
          ...(host.latest as { _state?: object })._state,
          services: {
            ok: false,
            failed_count: 1,
            watched_count: 2,
            pending_reboot: false,
            units: [
              { id: 'infohub-api', name: 'InfoHub API', kind: 'systemd', ok: true, detail: 'running' },
              { id: 'rusttools-api-1', name: 'rusttools-api-1', kind: 'docker', ok: false, detail: 'Exited' },
            ],
          },
        },
      },
    }
    render(<SystemPage {...props(withSvc)} />)
    expect(screen.getByText('Services')).toBeInTheDocument()
    expect(screen.getByText('1 down')).toBeInTheDocument()
    expect(screen.getByText('InfoHub API')).toBeInTheDocument()
    expect(screen.getByText('rusttools-api-1')).toBeInTheDocument()
  })

  it('hides Services when there are no units and no reboot', () => {
    const empty: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        _state: {
          ...(host.latest as { _state?: object })._state,
          services: { ok: true, failed_count: 0, watched_count: 0, pending_reboot: false, units: [] },
        },
      },
    }
    render(<SystemPage {...props(empty)} />)
    expect(screen.queryByText('Services')).not.toBeInTheDocument()
    expect(screen.queryByText('All clear')).not.toBeInTheDocument()
  })

  it('shows pending Windows updates on System', () => {
    const withWU: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        _state: {
          ...(host.latest as { _state?: object })._state,
          services: { ok: true, failed_count: 0, watched_count: 0, pending_reboot: false, pending_updates: 3, units: [] },
        },
      },
    }
    render(<SystemPage {...props(withWU)} />)
    expect(screen.getByText('Services')).toBeInTheDocument()
    expect(screen.getByText('3 updates')).toBeInTheDocument()
    expect(screen.getByText('3 Windows updates waiting')).toBeInTheDocument()
  })

  it('shows drive SMART and TLS expiry on System', () => {
    const withMaint: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        _state: {
          ...(host.latest as { _state?: object })._state,
          disk_health: {
            ok: true,
            drives: [
              {
                name: 'nvme0n1',
                model: 'Samsung SSD 990 PRO 2TB',
                media: 'nvme',
                health: 'healthy',
                smart: 'ok',
                temp_celsius: 42,
                wear_percent: 3,
              },
            ],
          },
          certs: {
            items: [
              {
                name: 'webmin',
                port: 10000,
                days_left: 40,
                expired: false,
                warning: false,
              },
            ],
          },
        },
      },
    }
    render(<SystemPage {...props(withMaint)} />)
    expect(screen.getByText('Drives')).toBeInTheDocument()
    expect(screen.getByText('Samsung SSD 990 PRO 2TB')).toBeInTheDocument()
    expect(screen.getByText('Expiry')).toBeInTheDocument()
    expect(screen.getByText('webmin')).toBeInTheDocument()
  })

  it('omits latency when the agent has not reported probes yet', () => {
    const without: HostSummary = {
      ...host,
      latest: {
        'cpu.usage_percent': { value: 12 },
        _state: { network: { local_ipv4: '192.168.1.10' } },
      },
    }
    render(<SystemPage {...props(without)} />)
    expect(screen.getByText('Network')).toBeInTheDocument()
    expect(screen.queryByText(/Cloudflare DNS/)).not.toBeInTheDocument()
  })

  it('shows swap and load only when they are actually interesting', () => {
    const quiet: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        'swap.used_percent': { value: 0.2 },
        'swap.total_bytes': { value: 16 * 1024 ** 3 },
        'cpu.load1': { value: 0.04 },
        'cpu.count': { value: 32 },
      },
    }
    const { rerender } = render(<SystemPage {...props(quiet)} />)
    expect(screen.queryByText('Swap')).not.toBeInTheDocument()
    expect(screen.queryByText('Load')).not.toBeInTheDocument()

    const busy: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        'swap.used_percent': { value: 19 },
        'swap.total_bytes': { value: 1024 ** 3 },
        'swap.used_bytes': { value: 0.19 * 1024 ** 3 },
        'cpu.load1': { value: 1.8 },
        'cpu.count': { value: 2 },
      },
    }
    rerender(<SystemPage {...props(busy)} />)
    expect(screen.getByText('Swap')).toBeInTheDocument()
    expect(screen.getByText('19%')).toBeInTheDocument()
    expect(screen.getByText('Load')).toBeInTheDocument()
    expect(screen.getByText('1.8 / 2')).toBeInTheDocument()
  })

  it('shows when local or public IPs have changed', () => {
    const changed: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        _state: {
          network: {
            local_ipv4: '192.168.1.11',
            public_ip: '198.51.100.2',
            latency: {
              ok_count: 3,
              fail_count: 0,
              avg_latency_ms: 14.2,
              max_latency_ms: 22,
              targets: [],
            },
            ip_changes: {
              public_ip: {
                previous: '203.0.113.8',
                current: '198.51.100.2',
                changed_at: new Date().toISOString(),
              },
            },
          },
        },
      },
    }
    render(<SystemPage {...props(changed)} />)
    expect(screen.getByText('198.51.100.2')).toBeInTheDocument()
    expect(screen.getByText(/Public was 203\.0\.113\.8/)).toBeInTheDocument()
  })
})

describe('SystemPage GPU usage', () => {
  beforeEach(() => {
    localStorage.setItem('infohub_token', 'kiosk')
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ host_id: 'desktop', metric: 'x', samples: [] })))
  })

  it('shows GPU usage beside CPU when the host reports it', () => {
    const withGpu: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        'gpu.usage_percent': { value: 22 },
        'temp.gpu_celsius': { value: 48 },
      },
    }
    render(<SystemPage {...props(withGpu)} />)
    expect(screen.getByText('CPU')).toBeInTheDocument()
    expect(screen.getByText('22%')).toBeInTheDocument()
    expect(screen.getByText('GPU', { exact: true })).toBeInTheDocument()
    expect(screen.getByText('GPU °C')).toBeInTheDocument()
    expect(screen.getByText('48°C')).toBeInTheDocument()
    expect(screen.getByText('GPU % (7d)')).toBeInTheDocument()
    const cpuChart = screen.getByText('CPU % (7d)')
    const gpuChart = screen.getByText('GPU % (7d)')
    expect(cpuChart.closest('[data-chart-sync]')).toBe(gpuChart.closest('[data-chart-sync]'))
    expect(cpuChart.closest('[data-chart-sync]')?.className).toMatch(/chart-grid-4/)
    expect(screen.getByText('RAM % (7d)').closest('[data-chart-sync]')).toBe(cpuChart.closest('[data-chart-sync]'))
    expect(screen.getByText('GPU °C (7d)').closest('[data-chart-sync]')?.className).toMatch(/chart-grid-4/)
  })

  it('hides GPU usage on hosts without a GPU metric', () => {
    render(<SystemPage {...props()} />)
    expect(screen.queryByText('GPU % (7d)')).not.toBeInTheDocument()
    expect(screen.queryByText('GPU °C')).not.toBeInTheDocument()
  })
})

describe('SystemPage CPU temperature', () => {
  beforeEach(() => {
    localStorage.setItem('infohub_token', 'kiosk')
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ host_id: 'desktop', metric: 'x', samples: [] })))
  })

  it('hides CPU temp when the host has no sensor', () => {
    render(<SystemPage {...props()} />)
    expect(screen.queryByText('Temp')).not.toBeInTheDocument()
    expect(screen.queryByText('CPU °C (7d)')).not.toBeInTheDocument()
    expect(screen.queryByText(/No CPU temperature sensor/)).not.toBeInTheDocument()
  })

  it('shows CPU temp when the host reports it', () => {
    const withTemp: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        'temp.cpu_celsius': { value: 61 },
      },
    }
    render(<SystemPage {...props(withTemp)} />)
    expect(screen.getByText('Temp')).toBeInTheDocument()
    expect(screen.getByText('61°C')).toBeInTheDocument()
    expect(screen.getByText('CPU °C (7d)')).toBeInTheDocument()
  })
})

describe('SystemPage hardware', () => {
  beforeEach(() => {
    localStorage.setItem('infohub_token', 'kiosk')
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ host_id: 'desktop', metric: 'x', samples: [] })))
  })

  it('lists hardware specs above Network', () => {
    const withHw: HostSummary = {
      ...host,
      arch: 'amd64',
      latest: {
        ...host.latest,
        'cpu.count': { value: 16 },
        'mem.total_bytes': { value: 32 * 1024 ** 3 },
        'disk.total_bytes': { value: 1024 ** 4 },
        _state: {
          ...(host.latest as { _state?: object })._state,
          platform: 'Microsoft Windows 11 Pro',
          platform_version: '25H2',
          hardware: {
            cpu_model: 'AMD Ryzen 9 7950X',
            cpu_cores: 32,
            cpu_physical: 16,
            ram_bytes: 32 * 1024 ** 3,
            gpu: 'NVIDIA GeForce RTX 4070 SUPER',
          },
        },
      },
    }
    render(<SystemPage {...props(withHw)} />)
    const hardware = screen.getByText('Hardware')
    const network = screen.getByText('Network')
    expect(hardware.compareDocumentPosition(network) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByText('AMD Ryzen 9 7950X · 16 cores / 32 threads')).toBeInTheDocument()
    expect(screen.getByText('NVIDIA GeForce RTX 4070 SUPER')).toBeInTheDocument()
  })
})

describe('SystemPage chart layout', () => {
  beforeEach(() => {
    localStorage.setItem('infohub_token', 'kiosk')
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ host_id: 'desktop', metric: 'x', samples: [] })))
  })

  it('uses a 3+2 grid when usage and both temps are present', () => {
    const desktop: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        'gpu.usage_percent': { value: 22 },
        'temp.cpu_celsius': { value: 61 },
        'temp.gpu_celsius': { value: 48 },
      },
    }
    render(<SystemPage {...props(desktop)} />)
    const grid = screen.getByText('CPU % (7d)').closest('[data-chart-sync]')
    expect(grid?.className).toMatch(/chart-grid-5/)
    expect(screen.getByText('GPU % (7d)')).toBeInTheDocument()
    expect(screen.getByText('RAM % (7d)')).toBeInTheDocument()
    expect(screen.getByText('CPU °C (7d)')).toBeInTheDocument()
    expect(screen.getByText('GPU °C (7d)')).toBeInTheDocument()
  })

  it('keeps a two-up grid when only CPU and RAM charts are present', () => {
    render(<SystemPage {...props()} />)
    expect(screen.getByText('CPU % (7d)').closest('[data-chart-sync]')?.className).toMatch(/chart-grid-2/)
  })

  it('requests 7d history for CPU, GPU, RAM, and temps', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL) =>
      Response.json({ host_id: 'desktop', metric: 'x', samples: [] }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const desktop: HostSummary = {
      ...host,
      latest: {
        ...host.latest,
        'gpu.usage_percent': { value: 22 },
        'temp.cpu_celsius': { value: 61 },
        'temp.gpu_celsius': { value: 48 },
      },
    }
    render(<SystemPage {...props(desktop)} />)
    await waitFor(() => {
      expect(fetchMock.mock.calls.length).toBeGreaterThan(3)
    })
    const urls = fetchMock.mock.calls.map((call) => String(call[0]))
    expect(urls.some((u) => u.includes('metric=cpu.usage_percent') && u.includes('hours=168'))).toBe(true)
    expect(urls.some((u) => u.includes('metric=gpu.usage_percent') && u.includes('hours=168'))).toBe(true)
    expect(urls.some((u) => u.includes('metric=mem.used_percent') && u.includes('hours=168'))).toBe(true)
    expect(urls.some((u) => u.includes('metric=temp.cpu_celsius') && u.includes('hours=168'))).toBe(true)
    expect(urls.some((u) => u.includes('metric=temp.gpu_celsius') && u.includes('hours=168'))).toBe(true)
  })
})
