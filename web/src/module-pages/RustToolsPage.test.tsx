import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import RustToolsPage, { isRecentAlarm, teamEventLabel, worldEventList } from './RustToolsPage'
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

const rustView = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    source: 'sqlite',
    database_path: '/opt/infohub/rusttools-data/rusttools.db',
    health: {
      status: 'ok',
      fcm: {
        configured: true,
        label: 'Chow FCM',
        days_remaining: 47,
        warning: false,
        expired: false,
        expires_at: '2026-09-29T22:53:34Z',
        registered_at: '2026-07-01T22:53:34Z',
      },
    },
    server: {
      name: 'RustLands | Monthly Large | No BP Wipe | NOOB FRIENDLY 7/2 7.2 2/7 2.7',
      endpoint: '45.45.239.173:28019',
      map_size: 5000,
      tracked_wipe_at: '2026-08-02T00:00:00Z',
    },
    fcm_credentials: [
      {
        label: 'Chow FCM',
        is_active: true,
        days_remaining: 47,
        warning: false,
        expired: false,
        registered_at: '2026-07-01T22:53:34Z',
        expires_at: '2026-09-29T22:53:34Z',
        active_server_name: 'RustLands',
      },
      {
        label: 'Wong FCM',
        is_active: false,
        days_remaining: 45,
        warning: false,
        expired: false,
        registered_at: '2026-06-30T01:14:07Z',
        expires_at: '2026-09-28T01:14:07Z',
      },
    ],
    inventory: { user_count: 7, entity_count: 0, alarms_paired: 1, switches_paired: 0 },
    recent_alarms: [{ name: 'Base Alarm', last_triggered_at: new Date().toISOString() }],
    recent_team_events: [
      { kind: 'died', name: 'ExhaustedDad', event: 'death', at: new Date().toISOString(), grid: 'L25' },
      { kind: 'joined', name: 'Damnshawty', event: 'connected', at: new Date().toISOString() },
    ],
    world_events: [{ label: 'Cargo spawned', at: new Date().toISOString() }],
  },
}

describe('RustTools page', () => {
  it('maps team verbs and recent alarms', () => {
    expect(teamEventLabel({ event: 'connected' })).toBe('joined')
    expect(teamEventLabel({ event: 'disconnected' })).toBe('left')
    expect(teamEventLabel({ kind: 'died' })).toBe('died')
    expect(isRecentAlarm(new Date().toISOString())).toBe(true)
    expect(isRecentAlarm(new Date(Date.now() - 2 * 3600_000).toISOString())).toBe(false)
    expect(worldEventList({ stats: {} })).toEqual([])
  })

  it('shows FCM, alarms, team events, and world events', () => {
    render(
      <RustToolsPage
        {...pageProps([
          host({
            id: 'rt',
            hostname: 'rusttools-a1',
            modules: [{ id: 'rusttools', enabled: true }],
            module_data: { rusttools: rustView },
          }),
        ])}
      />,
    )
    expect(screen.getByText('Chow FCM')).toBeTruthy()
    expect(screen.getByText('Wong FCM')).toBeTruthy()
    expect(screen.getByText('Base Alarm')).toBeTruthy()
    expect(screen.getByText(/ExhaustedDad died/)).toBeTruthy()
    expect(screen.getByText(/L25/)).toBeTruthy()
    expect(screen.getByText(/Damnshawty joined/)).toBeTruthy()
    expect(screen.getByText('Cargo spawned')).toBeTruthy()
    expect(screen.getAllByText(/47d/).length).toBeGreaterThan(0)
  })
})
