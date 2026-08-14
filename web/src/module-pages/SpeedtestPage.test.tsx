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
  },
  modules: [{ id: 'speedtest', enabled: true }],
  module_data: {
    speedtest: {
      schema_version: 1,
      quality: 'ok',
      observed_at: new Date().toISOString(),
      stale: false,
      data: { result: { provider: 'ookla', download_mbps: 950, upload_mbps: 940, ping_ms: 3 } },
    },
  },
}

function props(): ModulePageProps {
  return {
    dashboard: { generated_at: new Date().toISOString(), hosts: [host], pages: [] },
    hosts: [host],
    selectedHostId: 'desktop',
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('SystemPage speedtest', () => {
  beforeEach(() => {
    localStorage.setItem('infohub_token', 'kiosk')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo) => {
        const url = String(input)
        if (url.includes('speedtest.download_mbps')) {
          return Response.json({
            host_id: 'desktop',
            metric: 'speedtest.download_mbps',
            samples: [{ observed_at: '2026-08-13T19:00:00Z', value: 950 }],
          })
        }
        return Response.json({ host_id: 'desktop', metric: 'x', samples: [] })
      }),
    )
  })

  it('shows speedtest after network, not as a separate heading page', async () => {
    render(<SystemPage {...props()} />)
    expect(screen.getByRole('heading', { name: 'System' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Speedtest' })).not.toBeInTheDocument()
    expect(screen.getByText('950 Mbps')).toBeInTheDocument()

    const network = screen.getByText('Network')
    const speed = screen.getByText('Speedtest')
    expect(network.compareDocumentPosition(speed) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    const cpuChart = screen.getByText('CPU % (24h)')
    expect(cpuChart.compareDocumentPosition(network) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    await waitFor(() => {
      expect(screen.getByText('Download Mbps (7d)')).toBeInTheDocument()
    })
    const downChart = screen.getByText('Download Mbps (7d)')
    expect(speed.compareDocumentPosition(downChart) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    const perfGroup = screen.getByText('CPU % (24h)').closest('[data-chart-sync]')
    const speedGroup = downChart.closest('[data-chart-sync]')
    expect(perfGroup).toBeTruthy()
    expect(speedGroup).toBeTruthy()
    expect(perfGroup).not.toBe(speedGroup)
    expect(perfGroup?.getAttribute('data-chart-sync')).toMatch(/^perf-/)
    expect(speedGroup?.getAttribute('data-chart-sync')).toMatch(/^speed-/)
  })

  it('hides speedtest when the module is not enabled', () => {
    const without: HostSummary = {
      ...host,
      modules: [{ id: 'speedtest', enabled: false }, { id: 'weather', enabled: true }],
    }
    render(<SystemPage {...props()} hosts={[without]} dashboard={{ generated_at: new Date().toISOString(), hosts: [without], pages: [] }} />)
    expect(screen.getByRole('heading', { name: 'System' })).toBeInTheDocument()
    expect(screen.queryByText('Speedtest')).not.toBeInTheDocument()
    expect(screen.queryByText('950 Mbps')).not.toBeInTheDocument()
    expect(screen.queryByText('Download Mbps (7d)')).not.toBeInTheDocument()
  })
})
