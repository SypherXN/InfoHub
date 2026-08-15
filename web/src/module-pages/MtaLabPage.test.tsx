import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import MtaLabPage, { fmtPct, fmtUsdSigned, isOptionsStyleLane, laneApproachName, sortMtaLanes } from './MtaLabPage'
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

const mtaView = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    source: 'sqlite',
    database_path: '/opt/infohub/mtalab-data/mta_lab.db',
    market: { benchmark_symbol: 'SPY', benchmark_name: 'S&P 500 (SPY)' },
    mobile: {
      strategy_mode: 'paper',
      trading_enabled: false,
      kill_switch: false,
      total_equity_usd: 1100,
      open_alerts: 0,
      last_run_status: 'completed',
      last_run_at: new Date().toISOString(),
      preflight_ready: true,
      budget_ok: true,
      live_lane_id: 1,
      live_lane_name: 'Primary',
      total_return_pct: 10,
      daily_return_pct: 1,
      excess_return_pct: 6,
    },
    lanes: [
      {
        id: 2,
        name: 'Challenger',
        lane_role: 'shadow',
        status: 'active',
        strategy_version: 's2',
        equity_usd: 980,
        total_return_usd: -20,
        total_return_pct: -2,
        daily_return_usd: -5,
        daily_return_pct: -0.51,
        market_return_pct: 4,
        excess_return_pct: -6,
      },
      {
        id: 1,
        name: 'Primary',
        lane_role: 'live',
        status: 'active',
        strategy_version: 's1',
        equity_usd: 1100,
        total_return_usd: 100,
        total_return_pct: 10,
        daily_return_usd: 11,
        daily_return_pct: 1,
        cash_usd: 400,
        unrealized_pnl_usd: 100,
        market_return_pct: 4,
        excess_return_pct: 6,
        positions: [
          {
            symbol: 'AAPL',
            quantity: 2,
            avg_cost: 100,
            last_price: 150,
            market_value: 300,
            cost_basis: 200,
            unrealized_pnl: 100,
          },
        ],
        curve: [
          { at: '2026-08-10T14:00:00Z', equity_usd: 1000, lane_return_pct: 0, market_return_pct: 0 },
          { at: '2026-08-12T20:00:00Z', equity_usd: 1100, lane_return_pct: 10, market_return_pct: 4 },
        ],
      },
    ],
    alerts: { count: 0, titles: [] },
    intervention: { intervention_required: false, recommended_action: 'none', triggers: [] },
  },
}

describe('MTA Lab lane display', () => {
  it('sorts live lanes first', () => {
    expect(sortMtaLanes(mtaView.data.lanes).map((l) => l.name)).toEqual(['Primary', 'Challenger'])
  })

  it('formats returns like the MTA dashboard', () => {
    expect(fmtPct(10)).toBe('+10.00%')
    expect(fmtPct(-2)).toBe('-2.00%')
    expect(fmtUsdSigned(100)).toMatch(/^\+/)
    expect(fmtUsdSigned(-20)).toMatch(/^-/)
  })

  it('shows per-lane equity, returns, and SPY comparison', () => {
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: mtaView },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    expect(screen.getAllByText('Primary').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Challenger').length).toBeGreaterThan(0)
    expect(screen.getAllByText('$1,100.00').length).toBeGreaterThan(0)
    expect(screen.getAllByText('$980.00').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+10.00%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+6.00%').length).toBeGreaterThan(0)
    expect(screen.getByText('+$100.00')).toBeTruthy()
    expect(screen.getAllByText('SPY +4.00%').length).toBe(2)
    expect(screen.getByText(/vs buy-and-hold S&P 500 \(SPY\)/)).toBeTruthy()
    expect(screen.getByText(/first snapshot to last run/)).toBeTruthy()
    expect(screen.getByText(/Starting cash can differ/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Open Primary' })).toBeTruthy()
    expect(screen.getByText('1 holding · tap for detail')).toBeTruthy()
    expect(screen.getByRole('columnheader', { name: 'Lane' })).toBeTruthy()
    expect(screen.getAllByText('$1,100.00').length).toBeGreaterThan(1)
  })

  it('opens lane detail with holdings and charts, then returns', () => {
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: mtaView },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open Primary' }))
    expect(screen.getByRole('heading', { name: 'Primary' })).toBeTruthy()
    expect(screen.getByText('AAPL')).toBeTruthy()
    expect(screen.getByText(/2 sh · avg \$100\.00 · last \$150\.00 · \$300\.00/)).toBeTruthy()
    expect(screen.getByText('Equity curve')).toBeTruthy()
    expect(screen.getByText(/vs S&P 500 \(SPY\)/)).toBeTruthy()
    expect(screen.getByText('Holdings')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Back to MTA Lab' }))
    expect(screen.getByRole('heading', { name: 'MTA Lab' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Open Primary' })).toBeTruthy()
  })

  it('shows empty holdings copy when a lane has no positions', () => {
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: mtaView },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open Challenger' }))
    expect(screen.getByRole('heading', { name: 'Challenger' })).toBeTruthy()
    expect(screen.getByText('No simulated positions yet.')).toBeTruthy()
    expect(screen.getByText('Need at least two snapshots to chart equity.')).toBeTruthy()
  })

  it('shows paper option lots like the MTA dashboard', () => {
    const view = {
      ...mtaView,
      data: {
        ...mtaView.data,
        lanes: [
          ...mtaView.data.lanes,
          {
            id: 6,
            name: 'options-research',
            lane_role: 'research',
            status: 'active',
            plan_version: 'v6',
            equity_usd: 4850,
            cash_usd: 4750,
            reserved_usd: 1500,
            available_cash_usd: 3250,
            equity_mv_usd: 0,
            options_mv_usd: 100,
            unrealized_pnl_usd: 150,
            positions: [
              {
                symbol: 'AAPL 2026-09-18 180C',
                quantity: 1,
                avg_cost: 2.5,
                last_price: 3,
                market_value: 300,
                unrealized_pnl: 50,
                asset_class: 'option',
                option_right: 'call',
                side: 'long',
                contracts: 1,
              },
              {
                symbol: 'MSFT 2026-09-18 400P',
                quantity: -1,
                avg_cost: 3,
                last_price: 2,
                market_value: -200,
                unrealized_pnl: 100,
                asset_class: 'option',
                option_right: 'put',
                side: 'short',
                contracts: 1,
              },
            ],
          },
        ],
      },
    }
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: view },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    expect(screen.getAllByText('Options / mixed research').length).toBeGreaterThan(0)
    expect(screen.getByText('2 holdings · 2 options · tap for detail')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Open options-research' }))
    expect(screen.getByRole('heading', { name: 'options-research' })).toBeTruthy()
    expect(screen.getByText('AAPL 2026-09-18 180C')).toBeTruthy()
    expect(screen.getByText(/Call · long · 1 ct · avg \$2\.50 prem · last \$3\.00 prem · \$300\.00/)).toBeTruthy()
    expect(screen.getByText(/Put · short · −1 ct · avg \$3\.00 prem · last \$2\.00 prem · -\$200\.00/)).toBeTruthy()
    expect(screen.getByText('Reserved')).toBeTruthy()
    expect(screen.getByText('Options MV $100.00')).toBeTruthy()
  })

  it('labels DTE and options lanes like the MTA dashboard and lists all ten', () => {
    expect(laneApproachName('odte-index')).toBe('0DTE index')
    expect(laneApproachName('odte-reddit')).toBe('0DTE Reddit')
    expect(laneApproachName('1dte-news')).toBe('1DTE news')
    expect(laneApproachName('1dte-reddit-loose')).toBe('1DTE Reddit / loose')
    expect(isOptionsStyleLane('options-research')).toBe(true)
    expect(isOptionsStyleLane('odte-index')).toBe(true)
    expect(isOptionsStyleLane('1dte-reddit-loose')).toBe(true)
    expect(isOptionsStyleLane('primary')).toBe(false)

    const names = [
      'primary',
      'technical-trend',
      'news-event',
      'ticker-explorer',
      'reddit-research',
      'options-research',
      'odte-index',
      'odte-reddit',
      '1dte-news',
      '1dte-reddit-loose',
    ]
    const view = {
      ...mtaView,
      data: {
        ...mtaView.data,
        lanes: names.map((name, i) => ({
          id: i + 1,
          name,
          lane_role: 'research',
          status: 'active',
          plan_version: `v${i + 1}`,
          initial_cash_usd: i >= 5 ? 5000 : 1000,
          equity_usd: i >= 5 ? 5000 : 1000 + i,
          total_return_pct: i === 3 ? -2 : 1,
        })),
      },
    }
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: view },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    expect(screen.getByText(/10 · vs buy-and-hold S&P 500 \(SPY\)/)).toBeTruthy()
    expect(screen.getAllByText('0DTE index').length).toBeGreaterThan(0)
    expect(screen.getAllByText('0DTE Reddit').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1DTE news').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1DTE Reddit / loose').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Ticker discovery').length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Open odte-index' })).toBeTruthy()
    expect(screen.getByText('plan v7 · start $5,000.00')).toBeTruthy()
  })

  it('uses options-research empty holdings copy', () => {
    const view = {
      ...mtaView,
      data: {
        ...mtaView.data,
        lanes: [
          {
            id: 6,
            name: 'options-research',
            lane_role: 'research',
            status: 'active',
            equity_usd: 5000,
            cash_usd: 5000,
            positions: [],
          },
        ],
      },
    }
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: view },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open options-research' }))
    expect(screen.getByText(/Equity shares and option lots appear here after paper fills/)).toBeTruthy()
  })

  it('uses option holdings copy for a DTE lane with no fills yet', () => {
    const view = {
      ...mtaView,
      data: {
        ...mtaView.data,
        lanes: [
          {
            id: 7,
            name: 'odte-index',
            lane_role: 'research',
            status: 'active',
            plan_version: 'v7',
            initial_cash_usd: 5000,
            equity_usd: 5000,
            cash_usd: 5000,
            positions: [],
          },
        ],
      },
    }
    const homebot = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'mtalab', enabled: true }],
      module_data: { mtalab: view },
    })
    render(<MtaLabPage {...pageProps([homebot])} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open odte-index' }))
    expect(screen.getByRole('heading', { name: 'odte-index' })).toBeTruthy()
    expect(screen.getByText(/Equity shares and option lots appear here after paper fills/)).toBeTruthy()
  })
})
