import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import OverviewPage from './OverviewPage'
import type { ModulePageProps } from './registry'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

function props(hosts: HostSummary[]): ModulePageProps {
  return {
    dashboard: { generated_at: new Date().toISOString(), hosts, pages: [] },
    hosts,
    selectedHostId: hosts[0]?.id || '',
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('overview host tiles', () => {
  it('keeps the same labeled slots when a host only reports CPU/RAM/Disk', () => {
    const slim = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      os: 'linux',
      arch: 'arm64',
      latest: {
        'cpu.usage_percent': { value: 4 },
        'mem.used_percent': { value: 31 },
        'disk.used_percent': { value: 22 },
        'host.uptime_seconds': { value: 3600 },
        _state: {
          network: { local_ipv4: '10.0.0.8', tailscale: { ipv4: '100.64.1.1', online: true } },
        },
      },
    })
    const full = host({
      id: 'pc',
      hostname: 'MT-Desktop',
      os: 'windows',
      latest: {
        'cpu.usage_percent': { value: 18 },
        'mem.used_percent': { value: 55 },
        'disk.used_percent': { value: 40 },
        'temp.cpu_celsius': { value: 62 },
        'swap.used_percent': { value: 19 },
        'swap.total_bytes': { value: 1024 ** 3 },
        'swap.used_bytes': { value: 0.19 * 1024 ** 3 },
        'cpu.load1': { value: 4.2 },
        'cpu.count': { value: 4 },
        'host.uptime_seconds': { value: 86400 },
        _state: {
          network: {
            local_ipv4: '10.0.0.9',
            public_ip: '192.0.2.255',
            tailscale: { ipv4: '100.64.1.2', online: true },
          },
        },
      },
    })
    render(<OverviewPage {...props([slim, full])} />)

    const rust = screen.getByRole('button', { name: 'Open rusttools-a1' })
    const desktop = screen.getByRole('button', { name: 'Open MT-Desktop' })
    for (const card of [rust, desktop]) {
      for (const label of ['OS', 'Uptime', 'Seen', 'CPU', 'RAM', 'Disk', 'Temp', 'Swap', 'Load', 'LAN', 'Tailscale', 'Public']) {
        expect(within(card).getByText(label)).toBeInTheDocument()
      }
    }

    expect(within(rust).getByText('4%')).toBeInTheDocument()
    expect(within(rust).getByText('Temp').closest('.stat')).toHaveTextContent('—')
    expect(within(rust).getByText('Swap').closest('.stat')).toHaveTextContent('—')
    expect(within(rust).getByText('Load').closest('.stat')).toHaveTextContent('—')
    expect(within(rust).getByText('Public').closest('.host-card-slot-wrap')).toHaveTextContent('—')

    expect(within(desktop).getByText('62°C')).toBeInTheDocument()
    expect(within(desktop).getByText('19%')).toBeInTheDocument()
    expect(within(desktop).getByText('4.2 / 4')).toBeInTheDocument()
    expect(within(desktop).getByText('192.0.2.255')).toBeInTheDocument()
    expect(within(rust).getByText('100.64.1.1')).toBeInTheDocument()
    expect(within(rust).getByText('10.0.0.8')).toBeInTheDocument()
  })
})
