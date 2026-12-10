import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { HostSummary } from '../api'
import KestrelPage from './KestrelPage'
import type { ModulePageProps } from './registry'

vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return {
    ...actual,
    client: {
      ...actual.client,
      history: vi.fn(async () => ({ host_id: 'desk', metric: 'kestrel.decode_tps', samples: [] })),
    },
  }
})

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

describe('KestrelPage', () => {
  it('shows empty state when nothing is reporting', () => {
    render(<KestrelPage {...pageProps([])} />)
    expect(screen.getByText(/not reporting yet/i)).toBeInTheDocument()
  })

  it('shows NInfer, OpenCode, and OpenChamber', () => {
    render(
      <KestrelPage
        {...pageProps([
          host({
            id: 'desk',
            hostname: 'MT-Desktop',
            modules: [{ id: 'kestrel', enabled: true }],
            module_data: {
              kestrel: {
                schema_version: 1,
                quality: 'ok',
                observed_at: new Date().toISOString(),
                stale: false,
                data: {
                  ninfer_up: true,
                  shim_up: true,
                  listen_class: 'loopback',
                  listen_addr: '127.0.0.1:8080',
                  profile: '64k',
                  vision: false,
                  model_id: 'qwen3.8-27b',
                  opencode_up: true,
                  openchamber_up: true,
                  tokens: {
                    session: { requests: 3, prompt: 100, output: 20, total: 120 },
                    lifetime: { requests: 12, prompt: 1000, output: 40, total: 1040 },
                  },
                  gpu: { name: 'RTX', mem_used_mib: 18000, mem_total_mib: 32768, util_percent: 40, temp_c: 62 },
                },
              },
            },
          }),
        ])}
      />,
    )
    expect(screen.getByText('MT-Desktop')).toBeInTheDocument()
    expect(screen.getAllByText('Up')).toHaveLength(3)
    expect(screen.getByText('Open')).toBeInTheDocument()
    expect(screen.getByText('MTP')).toBeInTheDocument()
    expect(screen.getByText(/RTX/)).toBeInTheDocument()
    expect(screen.getByText(/Session 120 tokens/)).toBeInTheDocument()
    expect(screen.getByText(/All-time 1,040 tokens/)).toBeInTheDocument()
  })

  it('does not refetch history when observed_at changes', async () => {
    const { client } = await import('../api')
    const history = vi.mocked(client.history)
    history.mockClear()
    const mk = (observed_at: string) =>
      pageProps([
        host({
          id: 'desk2',
          hostname: 'MT-Desktop',
          module_data: { kestrel: { schema_version: 1, quality: 'ok', observed_at, stale: false, data: {} } },
        }),
      ])
    const { rerender } = render(<KestrelPage {...mk(new Date(1000).toISOString())} />)
    await waitFor(() => expect(history).toHaveBeenCalledTimes(5))
    rerender(<KestrelPage {...mk(new Date(6000).toISOString())} />)
    await Promise.resolve()
    expect(history).toHaveBeenCalledTimes(5)
  })
})
