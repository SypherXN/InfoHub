import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import AmpPage from './AmpPage'
import AmpPlayitPage from './AmpPlayitPage'
import PlayitPage from './PlayitPage'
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

const ampView = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    instance_count: 2,
    running_count: 2,
    instances: [
      { id: 'ads', name: 'ADS01', friendly_name: 'ADS01', module: 'ADS', running: true, state: 'Ready' },
      {
        id: 'pw',
        name: 'PalWorld01',
        friendly_name: 'PalWorld',
        module: 'GenericModule',
        module_display: 'Palworld',
        running: true,
        state: 'Ready',
        players: 2,
        players_max: 32,
        memory_used: 1217,
        memory_max: 15865,
        online: [{ name: 'Matt' }, { name: 'Alex' }],
        ports: [
          { name: 'Game Port', port: 57454, protocol: 'udp', listening: true },
          { name: 'REST API Port', port: 8212, protocol: 'tcp', listening: false },
        ],
        console: [
          { type: 'Console', text: 'Server started' },
          { type: 'Chat', text: 'Matt: hello' },
        ],
        console_source: 'amp',
      },
      {
        id: 'ab',
        name: 'AbioticFactor01',
        friendly_name: 'AbioticFactor',
        module: 'GenericModule',
        running: false,
        state: 'Stopped',
        update_available: true,
      },
      {
        id: 'mc',
        name: 'Meatballcraft01',
        friendly_name: 'Meatballcraft',
        module: 'Minecraft',
        running: true,
        state: 'Ready',
        tps: 19.8,
        ports: [{ name: 'Minecraft Server Address', port: 25566 }],
        online: [{ name: 'Steve', ping: 42 }],
      },
    ],
  },
}

const playitView = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    tunnel_count: 1,
    online_count: 1,
    tunnels: [
      {
        id: 't1',
        name: 'Palworld',
        online: true,
        tunnel_type: 'udp',
        addresses: [
          'bounce-cds.tun.ply.gg:57454',
          '147.185.221.24:57454',
          '[2602:fbaf:800::18]:57454',
          'bounce-cds.tun.ply.gg',
        ],
        local: '192.168.1.90:57454',
      },
      {
        id: 't2',
        name: 'Palworld',
        online: true,
        tunnel_type: 'tcp',
        addresses: ['mc.example:25566'],
        local: '127.0.0.1:25566',
      },
    ],
  },
}

describe('AMP / Game Access hide ADS', () => {
  const mgt = host({
    id: 'mgt',
    hostname: 'mgt-server',
    modules: [
      { id: 'amp', enabled: true },
      { id: 'playit', enabled: true },
    ],
    module_data: { amp: ampView, playit: playitView },
  })

  it('does not list ADS01 on the AMP page', () => {
    render(<AmpPage {...pageProps([mgt])} />)
    expect(screen.queryByText('ADS01')).not.toBeInTheDocument()
    expect(screen.getByText('PalWorld')).toBeInTheDocument()
  })

  it('does not list ADS01 on Game Access', () => {
    render(<AmpPlayitPage {...pageProps([mgt])} />)
    expect(screen.queryByText('ADS01')).not.toBeInTheDocument()
    expect(screen.getByText('PalWorld')).toBeInTheDocument()
    expect(screen.getByText('192.168.1.90:57454')).toBeInTheDocument()
    expect(screen.getByText('127.0.0.1:25566')).toBeInTheDocument()
  })

  it('matches tunnels by AMP port, not tunnel name', () => {
    render(<AmpPlayitPage {...pageProps([mgt])} />)
    const pal = screen.getByRole('button', { name: 'Open PalWorld' })
    const mc = screen.getByRole('button', { name: 'Open Meatballcraft' })
    expect(pal).toHaveTextContent('192.168.1.90:57454')
    expect(pal).not.toHaveTextContent('127.0.0.1:25566')
    expect(mc).toHaveTextContent('127.0.0.1:25566')
    expect(mc).not.toHaveTextContent('192.168.1.90:57454')
  })

  it('opens AMP instance detail from a Game Access card', () => {
    render(<AmpPlayitPage {...pageProps([mgt])} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open PalWorld' }))
    expect(screen.getByRole('heading', { name: 'PalWorld' })).toBeInTheDocument()
    expect(screen.getByText('Who is online')).toBeInTheDocument()
    expect(screen.getByText('Matt')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to game access' }))
    expect(screen.getByRole('heading', { name: 'Game Access' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open PalWorld' })).toBeInTheDocument()
  })
})

describe('PlayitPage addresses', () => {
  it('shows labeled join and IP rows instead of a dumped block', () => {
    const mgt = host({
      id: 'mgt',
      hostname: 'mgt-server',
      modules: [{ id: 'playit', enabled: true }],
      module_data: { playit: playitView },
    })
    render(<PlayitPage {...pageProps([mgt])} />)
    expect(screen.getAllByText('Join').length).toBeGreaterThan(0)
    expect(screen.getByText('bounce-cds.tun.ply.gg:57454')).toBeInTheDocument()
    expect(screen.getByText('147.185.221.24:57454')).toBeInTheDocument()
    expect(screen.getByText('IPv6')).toBeInTheDocument()
    expect(screen.getAllByText('Local').length).toBeGreaterThan(0)
    expect(screen.getByText('192.168.1.90:57454')).toBeInTheDocument()
  })
})

describe('AMP instance detail', () => {
  const mgt = host({
    id: 'mgt',
    hostname: 'mgt-server',
    modules: [{ id: 'amp', enabled: true }],
    module_data: { amp: ampView },
  })

  it('opens console and online players from an instance card', () => {
    render(<AmpPage {...pageProps([mgt])} />)
    expect(screen.getByText('1.2 GB / 15.5 GB')).toBeInTheDocument()
    expect(screen.getByText('Update')).toBeInTheDocument()
    expect(screen.getByText('19.8')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Open PalWorld' }))
    expect(screen.getByRole('heading', { name: 'PalWorld' })).toBeInTheDocument()
    expect(screen.getByText('Who is online')).toBeInTheDocument()
    expect(screen.getByText('Matt')).toBeInTheDocument()
    expect(screen.getByText('Alex')).toBeInTheDocument()
    expect(screen.getByText('Game Port · udp')).toBeInTheDocument()
    expect(screen.getByText('57454')).toBeInTheDocument()
    expect(screen.getByText('listening')).toBeInTheDocument()
    expect(screen.getByText('closed')).toBeInTheDocument()
    expect(screen.getByText('Server started')).toBeInTheDocument()
    expect(screen.getByText('Matt: hello')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to servers' }))
    fireEvent.click(screen.getByRole('button', { name: 'Open Meatballcraft' }))
    expect(screen.getByText('Steve · 42ms')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to servers' }))
    expect(screen.getByRole('heading', { name: 'AMP' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open PalWorld' })).toBeInTheDocument()
  })
})
