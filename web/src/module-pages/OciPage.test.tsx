import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import OverviewPage from './OverviewPage'
import OciPage, { pickOci } from './OciPage'
import type { ModulePageProps } from './registry'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

const ociView = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    staying_free: true,
    payg: true,
    approximate: true,
    home_region: 'us-sanjose-1',
    cost: { month_usd: null, billed: false, skipped: true, currency: 'USD' },
    caps: {
      ok: true,
      breaches: [],
      a1_ocpu: { used: 2, cap: 2, unit: 'OCPU', label: 'Ampere OCPU', ok: true },
      a1_gb: { used: 12, cap: 12, unit: 'GB', label: 'Ampere RAM', ok: true },
      e2_micro: { used: 1, cap: 2, unit: 'count', label: 'E2 Micro VMs', ok: true },
      block_gb: { used: 97, cap: 200, unit: 'GB', label: 'Block storage', ok: true },
      volume_backups: { used: 0, cap: 5, unit: 'count', label: 'Volume backups', ok: true },
    },
    reclaim: { worst: 'unknown', payg_exempt: true },
    instances: [
      {
        name: 'rusttools-a1',
        state: 'RUNNING',
        shape: 'VM.Standard.A1.Flex',
        ocpus: 2,
        memory_gb: 12,
        region: 'us-sanjose-1',
        always_free_shape: true,
        reclaim: { risk: 'unknown', cpu_p95: 4, memory_p95: 8, network_percent: 1, payg_exempt: true },
      },
    ],
  },
}

function pageProps(hosts: HostSummary[]): ModulePageProps {
  return {
    dashboard: { hosts, generated_at: new Date().toISOString() },
    hosts,
    selectedHostId: hosts[0]?.id || null,
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('pickOci', () => {
  it('requires the module to be enabled', () => {
    const h = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'oci', enabled: true }],
      module_data: { oci: ociView },
    })
    expect(pickOci([h])?.host.id).toBe('rt')
    expect(pickOci([{ ...h, modules: [{ id: 'oci', enabled: false }] }])).toBeNull()
  })
})

describe('OciPage', () => {
  it('shows tenancy caps and each VM', () => {
    const rt = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'oci', enabled: true }],
      module_data: { oci: ociView },
    })
    const hb = host({
      id: 'hb',
      hostname: 'homebot',
      modules: [{ id: 'oci', enabled: true }],
      module_data: {
        oci: {
          ...ociView,
          data: {
            ...ociView.data,
            instances: [
              {
                name: 'homebot',
                state: 'RUNNING',
                shape: 'VM.Standard.E2.1.Micro',
                ocpus: 1,
                memory_gb: 1,
                region: 'us-sanjose-1',
                always_free_shape: true,
                reclaim: { risk: 'unknown', cpu_p95: 2, payg_exempt: true },
              },
            ],
          },
        },
      },
    })
    render(<OciPage {...pageProps([rt, hb])} />)
    expect(screen.getByRole('heading', { name: 'OCI' })).toBeInTheDocument()
    expect(screen.getByText('Tenancy')).toBeInTheDocument()
    expect(screen.getByText('Approx')).toBeInTheDocument()
    expect(screen.getByText('2/2 OCPU')).toBeInTheDocument()
    expect(screen.getByText('budget email')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open rusttools-a1' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open homebot' })).toBeInTheDocument()
    expect(screen.getAllByText('PAYG').length).toBeGreaterThan(0)
    expect(screen.queryByText('reclaim likely')).not.toBeInTheDocument()
  })

  it('flags billed spend', () => {
    const h = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'oci', enabled: true }],
      module_data: {
        oci: {
          ...ociView,
          quality: 'error',
          data: {
            ...ociView.data,
            staying_free: false,
            approximate: false,
            cost: { month_usd: 1.25, billed: true, currency: 'USD' },
          },
        },
      },
    })
    render(<OciPage {...pageProps([h])} />)
    expect(screen.getByText('Billed')).toBeInTheDocument()
    expect(screen.getByText('$1.25')).toBeInTheDocument()
  })
})

describe('Overview does not embed OCI', () => {
  it('keeps OCI off Overview', () => {
    const h = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'oci', enabled: true }],
      module_data: { oci: ociView },
    })
    render(<OverviewPage {...pageProps([h])} />)
    expect(screen.queryByText('Tenancy')).not.toBeInTheDocument()
    expect(screen.queryByText('Approx')).not.toBeInTheDocument()
  })
})
