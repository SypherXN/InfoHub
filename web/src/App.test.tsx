import { render, screen, fireEvent } from '@testing-library/react'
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
              },
            ],
            pages: [
              { id: 'overview', kind: 'core', title: 'Overview', ui_page_id: 'overview' },
              { id: 'system', kind: 'core', title: 'System', ui_page_id: 'system' },
              { id: 'settings', kind: 'core', title: 'Settings', ui_page_id: 'settings' },
            ],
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
    expect(await screen.findByText('demo-host')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Next'))
    expect(await screen.findByRole('heading', { name: 'System' })).toBeInTheDocument()
    expect(screen.getByText('12%')).toBeInTheDocument()
  })
})
