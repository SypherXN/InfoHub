import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import MinecraftPage from './MinecraftPage'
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

function minecraftHost(data: Record<string, unknown>, over: Partial<HostSummary> = {}): HostSummary {
  return host({
    id: 'mcf',
    hostname: 'mcf-server',
    modules: [{ id: 'minecraft', enabled: true }],
    module_data: {
      minecraft: {
        schema_version: 1,
        quality: 'ok',
        observed_at: new Date().toISOString(),
        stale: false,
        data,
      },
    },
    ...over,
  })
}

describe('MinecraftPage', () => {
  it('shows an empty state when nothing is reporting', () => {
    render(<MinecraftPage {...pageProps([])} />)
    expect(screen.getByText(/not reporting yet/i)).toBeInTheDocument()
  })

  it('shows server, player, process, log, and crash details', () => {
    render(
      <MinecraftPage
        {...pageProps([
          minecraftHost({
            source: 'minecraft',
            fetched_at: new Date().toISOString(),
            server: {
              up: true,
              host: 'mcf-server',
              port: 25565,
              version: 'Sakura 26.2',
              protocol: 769,
              motd: "§aWong's Private Factions",
              latency_ms: 12.4,
              error: null,
            },
            players: { online: 2, max: 20, names: ['Steve', 'Alex'] },
            process: { running: true, pid: 4321, uptime_seconds: 90061, memory_mb: 2048 },
            logs: {
              errors_recent: 1,
              warnings_recent: 3,
              cant_keep_up_recent: 0,
              last_error: 'java.lang.NullPointerException: tick',
              age_seconds: 120,
            },
            crashes: { count: 2, latest_at: new Date(Date.now() - 3600 * 1000).toISOString() },
          }),
        ])}
      />,
    )
    expect(screen.getAllByText('mcf-server').length).toBeGreaterThan(0)
    expect(screen.getByText("Wong's Private Factions")).toBeInTheDocument()
    expect(screen.getByText(/mcf-server:25565 · Sakura 26.2 · protocol 769/)).toBeInTheDocument()
    expect(screen.getByText('Online')).toBeInTheDocument()
    expect(screen.getAllByText('2/20').length).toBeGreaterThan(0)
    expect(screen.getByText('Steve')).toBeInTheDocument()
    expect(screen.getByText('Alex')).toBeInTheDocument()
    expect(screen.getByText('12 ms')).toBeInTheDocument()
    expect(screen.getByText('Running')).toBeInTheDocument()
    expect(screen.getByText('1d 1h')).toBeInTheDocument()
    expect(screen.getByText('2.0 GB')).toBeInTheDocument()
    expect(screen.getByText('java.lang.NullPointerException: tick')).toBeInTheDocument()
    expect(screen.getByText('Last error · log updated 2m ago')).toBeInTheDocument()
    expect(screen.getByText('Latest 1h ago')).toBeInTheDocument()
  })

  it('lists join, leave and chat activity as plain text', () => {
    render(
      <MinecraftPage
        {...pageProps([
          minecraftHost({
            server: { up: true },
            activity: [
              { at: '2023-11-14T22:10:00Z', type: 'chat', player: 'Alex', text: '<b>hi</b> there' },
              { at: '2023-11-14T22:05:00Z', type: 'leave', player: 'Steve' },
              { at: null, type: 'join', player: 'Steve' },
              { at: null, type: 'bogus', player: 'Nope' },
            ],
          }),
        ])}
      />,
    )
    expect(screen.getByText('Activity')).toBeInTheDocument()
    expect(screen.getByText(/<b>hi<\/b> there/)).toBeInTheDocument()
    expect(document.querySelector('li b')).toBeNull()
    expect(screen.getByText('joined')).toBeInTheDocument()
    expect(screen.getByText('left')).toBeInTheDocument()
    expect(screen.queryByText('Nope')).toBeNull()
  })

  it('tolerates null activity and non-string chat text', () => {
    const { unmount } = render(
      <MinecraftPage {...pageProps([minecraftHost({ server: { up: true }, activity: null })])} />,
    )
    expect(screen.getByText('No recent player activity in the log')).toBeInTheDocument()
    unmount()
    render(
      <MinecraftPage
        {...pageProps([
          minecraftHost({
            server: { up: true },
            activity: [{ at: null, type: 'chat', player: 'Alex', text: { evil: 1 } }],
          }),
        ])}
      />,
    )
    expect(screen.getByText('Alex')).toBeInTheDocument()
    expect(screen.queryByText(/object Object/)).toBeNull()
  })

  it('tolerates payloads without activity', () => {
    render(<MinecraftPage {...pageProps([minecraftHost({ server: { up: true } })])} />)
    expect(screen.getByText('No recent player activity in the log')).toBeInTheDocument()
  })

  it('handles an offline server with null fields', () => {
    render(
      <MinecraftPage
        {...pageProps([
          minecraftHost({
            server: {
              up: false,
              host: 'mcf-server',
              port: 25565,
              version: null,
              protocol: null,
              motd: null,
              latency_ms: null,
              error: 'connect ECONNREFUSED 10.0.0.4:25565',
            },
            players: { online: null, max: null, names: [] },
            process: { running: true, pid: 99, uptime_seconds: null, memory_mb: null },
            logs: {
              errors_recent: null,
              warnings_recent: null,
              cant_keep_up_recent: null,
              last_error: null,
              age_seconds: null,
            },
            crashes: { count: 0, latest_at: null },
          }),
        ])}
      />,
    )
    expect(screen.getByText('Offline')).toBeInTheDocument()
    expect(screen.getByText('Server is offline')).toBeInTheDocument()
    expect(screen.getByText(/ECONNREFUSED/)).toBeInTheDocument()
    expect(screen.getByText(/version unknown/)).toBeInTheDocument()
    expect(screen.getByText('Logs not reported')).toBeInTheDocument()
    expect(screen.getByText('No crash reports found')).toBeInTheDocument()
    expect(screen.getByText('None')).toBeInTheDocument()
  })
})
