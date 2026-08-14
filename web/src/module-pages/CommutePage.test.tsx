import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import { CommuteCard, pickCommute } from './CommutePage'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

const view = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    origin_label: 'Home',
    destination_label: 'JSC',
    traffic: false,
    outbound: { duration_min: 11.4, distance_mi: 5.0, summary: 'Broadway' },
    inbound: { duration_min: 12.1, distance_mi: 5.1, summary: 'Broadway' },
  },
}

describe('pickCommute', () => {
  it('requires the module to be enabled', () => {
    const h = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'commute', enabled: true }],
      module_data: { commute: view },
    })
    expect(pickCommute([h])?.host.id).toBe('rt')
    expect(pickCommute([{ ...h, modules: [{ id: 'commute', enabled: false }] }])).toBeNull()
  })
})

describe('CommuteCard', () => {
  it('shows both directions without a host name', () => {
    const h = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'commute', enabled: true }],
      module_data: { commute: view },
    })
    render(<CommuteCard hosts={[h]} />)
    expect(screen.getByText('Commute')).toBeInTheDocument()
    expect(screen.getByText('To JSC')).toBeInTheDocument()
    expect(screen.getByText('11 min')).toBeInTheDocument()
    expect(screen.getByText('To Home')).toBeInTheDocument()
    expect(screen.getByText('12 min')).toBeInTheDocument()
    expect(screen.getByText(/Broadway/)).toBeInTheDocument()
    expect(screen.queryByText('rusttools-a1')).not.toBeInTheDocument()
  })
})
