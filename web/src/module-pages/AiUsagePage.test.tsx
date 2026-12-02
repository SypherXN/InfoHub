import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import AiUsagePage, { windowLabel, windowText } from './AiUsagePage'
import type { ModulePageProps } from './registry'

function props(hosts: HostSummary[]): ModulePageProps {
  return {
    dashboard: { hosts, generated_at: new Date().toISOString(), pages: [] },
    hosts,
    selectedHostId: null,
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('AiUsagePage', () => {
  it('shows an empty state', () => {
    render(<AiUsagePage {...props([])} />)
    expect(screen.getByText(/not reporting yet/i)).toBeInTheDocument()
  })

  it('shows providers, percentages and credits', () => {
    const host: HostSummary = {
      id: 'd',
      hostname: 'MT-Desktop',
      last_seen_at: new Date().toISOString(),
      stale: false,
      modules: [{ id: 'aiusage', enabled: true }],
      module_data: {
        aiusage: {
          schema_version: 1,
          quality: 'ok',
          observed_at: new Date().toISOString(),
          stale: false,
          data: {
            providers: [
              { id: 'codex', label: 'Codex', authenticated: true, windows: [{ name: 'primary_5h', used_percent: 100 }] },
              { id: 'zen', label: 'OpenCode Zen', authenticated: true, windows: [{ name: 'credits_balance', balance_usd: 11.34 }] },
            ],
          },
        },
      },
    }
    render(<AiUsagePage {...props([host])} />)
    expect(screen.getByText('Codex')).toBeInTheDocument()
    expect(screen.getByText('100% used')).toBeInTheDocument()
    expect(screen.getByText('$11.34')).toBeInTheDocument()
  })

  it('formats labels', () => {
    expect(windowLabel('secondary_7d')).toBe('7 day')
    expect(windowText({ name: 'x', used_percent: 4.4 })).toBe('4% used')
  })
})
