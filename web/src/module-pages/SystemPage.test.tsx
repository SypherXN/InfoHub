import { render, screen } from '@testing-library/react'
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
    expect(screen.getByText('GPU % (24h)')).toBeInTheDocument()
    const cpuChart = screen.getByText('CPU % (24h)')
    const gpuChart = screen.getByText('GPU % (24h)')
    expect(cpuChart.closest('[data-chart-sync]')).toBe(gpuChart.closest('[data-chart-sync]'))
  })

  it('hides GPU usage on hosts without a GPU metric', () => {
    render(<SystemPage {...props()} />)
    expect(screen.queryByText('GPU % (24h)')).not.toBeInTheDocument()
    expect(screen.queryByText('GPU °C')).not.toBeInTheDocument()
  })
})
