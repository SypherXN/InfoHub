import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import EftToolsPage, { siteLabel, tlsLabel } from './EftToolsPage'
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

const eftView = {
  schema_version: 1,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    source: 'local',
    public_host: 'efttools.example.com',
    probe_url: 'http://127.0.0.1:8088/',
    health: { status: 'ok', ok: true },
    http: { ok: true, status_code: 200, latency_ms: 1.4, app_title: true },
    https: { ok: true, status_code: 200, latency_ms: 8.2 },
    tls: {
      ok: true,
      days_left: 64,
      expires_at: '2026-10-26T00:00:00Z',
      warning: false,
      expired: false,
    },
    docker: {
      available: true,
      found: true,
      running: true,
      status: 'running',
      started_at: new Date(Date.now() - 46 * 60_000).toISOString(),
      image: 'efttools-web',
      name: 'efttools-web',
    },
  },
}

describe('EFT Tools page', () => {
  it('labels site and TLS', () => {
    expect(siteLabel({ health: { ok: true }, http: { ok: true } })).toBe('Up')
    expect(siteLabel({ health: { ok: false }, http: { ok: false } })).toBe('Down')
    expect(tlsLabel({ days_left: 64 })).toBe('64d left')
    expect(tlsLabel({ expired: true, days_left: 0 })).toBe('Expired')
  })

  it('shows local HTTP, HTTPS, TLS, and container', () => {
    render(
      <EftToolsPage
        {...pageProps([
          host({
            id: 'rt',
            hostname: 'rusttools-a1',
            modules: [{ id: 'efttools', enabled: true }],
            module_data: { efttools: eftView },
          }),
        ])}
      />,
    )
    expect(screen.getByText('EFT Tools')).toBeTruthy()
    expect(screen.getByText('Up')).toBeTruthy()
    expect(screen.getByText('200')).toBeTruthy()
    expect(screen.getByText('64d left')).toBeTruthy()
    expect(screen.getByText('Running')).toBeTruthy()
    expect(screen.getByText('efttools.example.com')).toBeTruthy()
    expect(screen.getByText('efttools-web')).toBeTruthy()
    expect(screen.getByText('OK')).toBeTruthy()
  })
})
