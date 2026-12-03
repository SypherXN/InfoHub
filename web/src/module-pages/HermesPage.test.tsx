import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import HermesPage from './HermesPage'
import type { ModulePageProps } from './registry'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return { last_seen_at: new Date().toISOString(), stale: false, ...over }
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

function hermesHost(
  data: Record<string, unknown>,
  over: Partial<HostSummary> = {},
  quality = 'ok',
  stale = false,
): HostSummary {
  return host({
    id: 'mcf',
    hostname: 'mcf-server',
    modules: [{ id: 'hermes', enabled: true }],
    module_data: {
      hermes: {
        schema_version: 1,
        quality,
        observed_at: new Date().toISOString(),
        stale,
        data,
      },
    },
    ...over,
  })
}

const BASE = {
  hermes: {
    home: 'C:\\Users\\fhanz\\AppData\\Local\\hermes',
    found: true,
    version: '0.23.6',
    release_date: '2026.9.24',
    channel: 'stable',
    revision: 'a6d60eda2aa6',
    install_method: 'git',
    python: '3.14.9',
    update: 'Up to date',
    cli: true,
  },
  gateway: { running: true, state: 'running', uptime_seconds: 7200, active_agents: 2 },
  webapp: {
    reachable: true,
    overall: 'ok',
    host: '127.0.0.1',
    port: 9119,
    public_url: 'https://mcf-server.tail38a26a.ts.net',
    auth_required: true,
    auth_providers: ['basic'],
    platforms: { configured: 1, connected: 1 },
  },
  plugins: {
    total: 60,
    enabled: 57,
    disabled_count: 1,
    disabled: ['disk-cleanup'],
    community: ['conduit_push'],
    cli_ok: true,
    by_category: [{ category: 'browser', total: 3, enabled: 3 }],
    items: [
      { name: 'browser-browser-use', version: '1.0.0', status: 'enabled', category: 'browser', kind: 'backend' },
      { name: 'disk-cleanup', version: '2.0.0', status: 'not enabled', category: 'disk-cleanup', kind: 'utility' },
    ],
  },
  skills: { total: 46, by_category: [{ category: 'coding', count: 1 }], items: [{ name: 'review', category: 'coding' }] },
  cron: {
    total: 2,
    enabled: 1,
    failed: [],
    items: [
      { id: 'j1', name: 'nightly-memory-tidy', schedule: '0 3 * * *', enabled: true, state: 'scheduled' },
      { id: 'j2', name: 'uscis-case-status', schedule: '0 10 * * *', enabled: false, state: 'paused' },
    ],
  },
  mcp_servers: [{ name: 'crosswalk', url: 'https://mcp.crosswalk.to', enabled: true, auth: 'oauth' }],
  platforms: [{ name: 'webhook', enabled: true, port: 8644 }],
  model: { default: 'deepseek-v4.1-flash', provider: 'opencode-go' },
  notes: [],
}

describe('HermesPage', () => {
  it('shows a future next run as a countdown, not "0s ago"', () => {
    const future = new Date(Date.now() + 3 * 3600 * 1000).toISOString()
    const data = {
      ...BASE,
      cron: { ...BASE.cron, items: [{ id: 'j1', name: 'nightly-memory-tidy', schedule: '0 3 * * *', enabled: true, next_run_at: future }] },
    }
    render(<HermesPage {...pageProps([hermesHost(data)])} />)
    expect(screen.getByText(/0 3 \* \* \* · next in 3h/)).toBeTruthy()
    expect(screen.queryByText(/· next 0s ago/)).toBeNull()
  })

  it('shows an empty state when nothing is reporting', () => {
    render(<HermesPage {...pageProps([])} />)
    expect(screen.getByText(/Hermes is not reporting yet/)).toBeTruthy()
  })

  it('renders version, gateway, plugin and cron summary', () => {
    render(<HermesPage {...pageProps([hermesHost(BASE)])} />)
    expect(screen.getByText('Hermes 0.23.6')).toBeTruthy()
    expect(screen.getByText('Up to date')).toBeTruthy()
    expect(screen.getByText('Running')).toBeTruthy()
    expect(screen.getByText('1/1')).toBeTruthy()
    expect(screen.getByText(/Off: disk-cleanup/)).toBeTruthy()
    expect(screen.getByText('nightly-memory-tidy')).toBeTruthy()
    expect(screen.getByText(/Model deepseek-v4.1-flash/)).toBeTruthy()
    expect(screen.getByText('MCP · crosswalk')).toBeTruthy()
    expect(screen.getByText('Platform · webhook')).toBeTruthy()
  })

  it('exposes the full plugin and skill inventory on demand', () => {
    render(<HermesPage {...pageProps([hermesHost(BASE)])} />)
    expect(screen.getByText('Show all 2 plugins')).toBeTruthy()
    expect(screen.getByText('browser-browser-use')).toBeTruthy()
    expect(screen.getByText('Show all 1 skills')).toBeTruthy()
  })

  it('flags failing cron jobs and surfaces collector errors', () => {
    const data = {
      ...BASE,
      cron: { ...BASE.cron, failed: ['uscis-case-status'], items: [
        { id: 'j2', name: 'uscis-case-status', schedule: '0 10 * * *', enabled: true, failure_streak: 3, last_status: 'failed' },
      ] },
    }
    render(
      <HermesPage
        {...pageProps([hermesHost(data, {}, 'degraded')])}
      />,
    )
    expect(screen.getByText('1 failing')).toBeTruthy()
    expect(screen.getByText('failing')).toBeTruthy()
  })

  it('shows a missing home as an error', () => {
    render(
      <HermesPage
        {...pageProps([
          hermesHost({ hermes: { found: false }, collected_at: new Date().toISOString() }, {}, 'error'),
        ])}
      />,
    )
    expect(screen.getByText('Hermes version unknown')).toBeTruthy()
    expect(screen.getByText('Down')).toBeTruthy()
  })

  it('omits Bots section for old payloads without data.bots and shows empty state for empty list', () => {
    const { rerender } = render(<HermesPage {...pageProps([hermesHost(BASE)])} />)
    expect(screen.queryByRole('region', { name: 'Bots' })).toBeNull()

    rerender(<HermesPage {...pageProps([hermesHost({ ...BASE, bots: [] })])} />)
    const section = screen.getByRole('region', { name: 'Bots' })
    expect(within(section).getByText('0 detected')).toBeTruthy()
    expect(within(section).getByText('No bots reported')).toBeTruthy()
  })

  it('renders every reported bot with transport and separate connector states', () => {
    const data = {
      ...BASE,
      bots: [
        {
          id: 'default',
          name: 'Hermes',
          status: 'running',
          transport: 'shared',
          platforms: [{ name: 'webhook', state: 'connected' }],
        },
        {
          id: 'forge',
          name: 'Forge',
          status: 'running',
          transport: 'shared',
        },
        {
          id: 'atlas',
          name: 'Atlas',
          status: 'stopped',
          transport: 'standalone',
          platforms: [{ name: 'discord', state: 'disconnected' }],
        },
        {
          id: 'orphan',
          name: 'Orphan',
          status: 'unknown',
        },
      ],
    }
    render(<HermesPage {...pageProps([hermesHost(data)])} />)
    const section = screen.getByRole('region', { name: 'Bots' })
    expect(within(section).getByText('2/4 running')).toBeTruthy()
    expect(within(section).getByText('Hermes')).toBeTruthy()
    expect(within(section).getByText('Forge')).toBeTruthy()
    expect(within(section).getByText('Atlas')).toBeTruthy()
    expect(within(section).getByText('Orphan')).toBeTruthy()
    expect(within(section).getAllByText('Running')).toHaveLength(2)

    const stoppedBadge = within(section).getByText('Stopped')
    expect(stoppedBadge.className).toContain('error')

    const unknownBadge = within(section).getByText('Unknown')
    expect(unknownBadge.className).toContain('warn')

    expect(within(section).getAllByText('Shared gateway')).toHaveLength(2)
    expect(within(section).getByText('Standalone')).toBeTruthy()
    expect(within(section).getByText('webhook: connected')).toBeTruthy()
    expect(within(section).getByText('discord: disconnected')).toBeTruthy()
    expect(within(section).queryByText(/No separate connector/i)).toBeNull()

    const rows = within(section).getAllByRole('listitem')
    expect(rows).toHaveLength(4)
    expect(rows[3].children).toHaveLength(1)
  })

  it('handles non-string status, transport, and connector state values safely', () => {
    const data = {
      ...BASE,
      bots: [
        {
          id: 'default',
          name: 'Hermes',
          status: 123,
          transport: 456,
          platforms: [{ name: 'webhook', state: { bad: true } }],
        },
      ],
    }
    render(<HermesPage {...pageProps([hermesHost(data)])} />)
    const section = screen.getByRole('region', { name: 'Bots' })
    expect(within(section).getByText('0/1 running')).toBeTruthy()
    const statusBadge = within(section).getByText('Unknown')
    expect(statusBadge.className).toContain('warn')
    const connectorBadge = within(section).getByText('webhook: unknown')
    expect(connectorBadge.className).toContain('warn')
  })

  it('does not present stale bot rows as currently running', () => {
    const data = {
      ...BASE,
      bots: [
        {
          id: 'default',
          name: 'Hermes',
          status: 'running',
          transport: 'shared',
          platforms: [{ name: 'webhook', state: 'connected' }],
        },
        {
          id: 'forge',
          name: 'Forge',
          status: 'unknown',
          transport: 'shared',
        },
      ],
    }
    render(<HermesPage {...pageProps([hermesHost(data, {}, 'ok', true)])} />)
    const section = screen.getByRole('region', { name: 'Bots' })
    expect(section.className).toContain('stale')
    expect(within(section).getByText(/Stale/)).toBeTruthy()
    expect(within(section).getByText(/Last reported state/)).toBeTruthy()
    expect(within(section).queryByText('Running')).toBeNull()
    const statusBadge = within(section).getByText('Last seen running')
    expect(statusBadge.className).toContain('warn')
    expect(statusBadge.className).not.toContain('ok')
    const connectorBadge = within(section).getByText('webhook: connected')
    expect(connectorBadge.className).not.toContain('ok')
    expect(within(section).getByText('Last seen unknown')).toBeTruthy()
  })
})
