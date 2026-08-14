import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { AdminPairingCard, KioskPairingCard } from './KioskPairing'

describe('kiosk pairing UI', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
  })

  it('requests a 6-digit code', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo) => {
        const url = String(input)
        if (url.includes('/enroll/request/poll')) {
          return Response.json({ status: 'pending' })
        }
        if (url.includes('/enroll/request')) {
          return Response.json(
            {
              request_id: 'r1',
              claim_token: 'claim_x',
              code: '482193',
              expires_at: new Date(Date.now() + 600_000).toISOString(),
              poll_after_seconds: 2,
            },
            { status: 201 },
          )
        }
        return new Response('not found', { status: 404 })
      }),
    )

    render(<KioskPairingCard />)
    fireEvent.click(screen.getByRole('button', { name: 'Request enrollment' }))
    expect(await screen.findByLabelText('Enrollment code')).toHaveTextContent('482 193')
    expect(screen.getByText(/Waiting for admin approval/)).toBeInTheDocument()
  })

  it('lets an admin approve a code', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/admin/enroll-requests/approve')) {
        expect(JSON.parse(String(init?.body)).code).toBe('482193')
        return Response.json({
          request_id: 'r1',
          hostname: 'lenovo-tab-one',
          role: 'kiosk',
          device_id: 'd1',
          status: 'approved',
        })
      }
      if (url.includes('/admin/enroll-requests')) {
        return Response.json({
          requests: [{ id: 'r1', hostname: 'lenovo-tab-one', status: 'pending', created_at: new Date().toISOString(), expires_at: new Date().toISOString() }],
        })
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<AdminPairingCard />)
    expect(await screen.findByText(/lenovo-tab-one/)).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('123 456'), { target: { value: '482193' } })
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => {
      expect(screen.getByText('Approved lenovo-tab-one')).toBeInTheDocument()
    })
  })
})
