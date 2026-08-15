import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import SettingsPage from './SettingsPage'
import type { ModulePageProps } from './registry'

const hosts = [
  {
    id: 'desktop',
    hostname: 'MT-Desktop',
    last_seen_at: new Date().toISOString(),
    stale: false,
  },
]

function props(over: Partial<ModulePageProps> = {}): ModulePageProps {
  return {
    dashboard: { generated_at: new Date().toISOString(), hosts, pages: [] },
    hosts,
    selectedHostId: 'desktop',
    onSelectHost: () => {},
    adminMode: true,
    ...over,
  }
}

describe('SettingsPage admin', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('infohub_token', 'admin')
    localStorage.setItem('infohub_role', 'admin')
  })

  it('renders when admin module config omits installed/modules', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo) => {
        const url = String(input)
        if (url.includes('/admin/enroll-requests')) {
          return Response.json({ requests: [] })
        }
        if (url.includes('/admin/site-config')) {
          return Response.json({
            path: '/var/lib/infohub/site.json',
            configured_path: '',
            exists: false,
            config: { home: { label: 'Home' }, work: { label: 'Work' } },
          })
        }
        return Response.json({
          host_id: 'desktop',
          revision: 1,
        })
      }),
    )

    render(<SettingsPage {...props()} />)
    expect(screen.getByRole('heading', { name: 'Settings' })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByText('No modules installed on this host.')).toBeInTheDocument()
    })
    expect(screen.getByText('Create enrollment token')).toBeInTheDocument()
    expect(screen.getByText('Approve kiosk')).toBeInTheDocument()
    expect(screen.getByText('InfoHub database')).toBeInTheDocument()
    expect(screen.getByText('Home & work')).toBeInTheDocument()
    expect(screen.getByText(/keeping 7 days/)).toBeInTheDocument()
  })
})
