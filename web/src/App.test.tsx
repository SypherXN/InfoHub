import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, expect, it, beforeEach, vi } from 'vitest'
import App from './App'

describe('touchscreen shell', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('infohub_token', 'test')
    localStorage.setItem('infohub_role', 'admin')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo) => {
        const url = String(input)
        if (url.includes('/dashboard/stream')) {
          return new Response(null, { status: 204 })
        }
        if (url.includes('/dashboard')) {
          return Response.json({
            generated_at: new Date().toISOString(),
            hosts: [
              {
                id: 'h1',
                hostname: 'demo-host',
                os: 'linux',
                arch: 'amd64',
                last_seen_at: new Date().toISOString(),
                stale: false,
                latest: {
                  'cpu.usage_percent': { value: 12, unit: 'percent' },
                  'mem.used_percent': { value: 40, unit: 'percent' },
                  'disk.used_percent': { value: 55, unit: 'percent' },
                },
                modules: [{ id: 'homebot', enabled: true }],
                module_data: {
                  homebot: {
                    schema_version: 1,
                    data: { attention: [] },
                    quality: 'ok',
                    observed_at: new Date().toISOString(),
                    stale: false,
                  },
                },
              },
              {
                id: 'h2',
                hostname: 'other-host',
                os: 'linux',
                arch: 'amd64',
                last_seen_at: new Date().toISOString(),
                stale: false,
                latest: {
                  'cpu.usage_percent': { value: 3, unit: 'percent' },
                },
              },
            ],
            pages: [],
          })
        }
        return new Response('not found', { status: 404 })
      }),
    )
  })

  it('renders overview and navigates with next button at Lenovo-like viewport', async () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1340 })
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Open demo-host' })).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Next'))
    expect(await screen.findByRole('heading', { name: 'Tailscale' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'demo-host' }))
    expect(await screen.findByRole('heading', { name: 'System' })).toBeInTheDocument()
    expect(screen.getByText('12%')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'System', selected: true })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'HomeBot' })).toBeInTheDocument()
  })

  it('opens a host from the overview tile and switches inner module tabs', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Open other-host' }))
    expect(await screen.findByRole('heading', { name: 'System' })).toBeInTheDocument()
    expect(screen.getByText('3%')).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'HomeBot' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'demo-host' }))
    fireEvent.click(screen.getByRole('tab', { name: 'HomeBot' }))
    expect(await screen.findByRole('heading', { name: 'HomeBot' })).toBeInTheDocument()
  })

  it('does not refetch the dashboard when switching device tabs', async () => {
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    const dashboardCalls = () =>
      vi.mocked(fetch).mock.calls.filter(([input]) => {
        const url = String(input)
        return url.includes('/dashboard') && !url.includes('/stream')
      }).length
    await waitFor(() => expect(dashboardCalls()).toBeGreaterThan(0))
    const before = dashboardCalls()
    fireEvent.click(screen.getByRole('tab', { name: 'demo-host' }))
    expect(await screen.findByRole('heading', { name: 'System' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'other-host' }))
    expect(await screen.findByText('3%')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Overview' }))
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    expect(dashboardCalls()).toBe(before)
  })
})
