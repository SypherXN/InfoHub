import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import DeskPage from './DeskPage'
import type { ModulePageProps } from './registry'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

function pageProps(hosts: HostSummary[]): ModulePageProps {
  return {
    dashboard: { hosts, generated_at: new Date().toISOString(), pages: [] },
    hosts,
    selectedHostId: hosts[0]?.id || null,
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('DeskPage', () => {
  it('shows an empty state when nothing is reporting', () => {
    render(<DeskPage {...pageProps([])} />)
    expect(screen.getByText(/not reporting yet/i)).toBeInTheDocument()
  })

  it('shows OpenCode, OpenChamber, Chrome Remote Desktop, and NInfer', () => {
    render(
      <DeskPage
        {...pageProps([
          host({
            id: 'desk',
            hostname: 'MT-Desktop',
            modules: [{ id: 'desk', enabled: true }],
            module_data: {
              desk: {
                schema_version: 1,
                quality: 'ok',
                observed_at: new Date().toISOString(),
                stale: false,
                data: {
                  opencode: {
                    up: true,
                    listen: 'loopback',
                    sessions: {
                      known: true,
                      open: 2,
                      busy: 1,
                      active: { project: 'InfoHub', provider: 'ninfer', model: 'qwen3.8-27b', busy: true },
                    },
                  },
                  openchamber: {
                    up: true,
                    listen: 'loopback',
                    health: { ok: true, version: '2.1.0', runtime: 'desktop', opencode_ready: true },
                  },
                  chrome_remote_desktop: { installed: true, service: 'running', process: true, state: 'online' },
                  ninfer: { up: true, http: true, listen: 'loopback', loaded: true, model_id: 'qwen3.8-27b', profile: '64k', expected: 'qwen3.8-27b' },
                },
              },
            },
          }),
        ])}
      />,
    )
    expect(screen.getByText('MT-Desktop')).toBeInTheDocument()
    expect(screen.getByText('OpenCode')).toBeInTheDocument()
    expect(screen.getByText('OpenChamber')).toBeInTheDocument()
    expect(screen.getByText('Chrome Remote Desktop')).toBeInTheDocument()
    expect(screen.getByText('NInfer')).toBeInTheDocument()
    expect(screen.getByText(/InfoHub · ninfer · qwen3.8-27b/)).toBeInTheDocument()
    expect(screen.getByText(/v2.1.0 · desktop · OpenCode ready/)).toBeInTheDocument()
    expect(screen.getByText('Service running')).toBeInTheDocument()
    expect(screen.getByText('qwen3.8-27b · 64k')).toBeInTheDocument()
  })
})
