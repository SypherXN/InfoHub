import { fireEvent, render, screen } from '@testing-library/react'
import { lazy, Suspense } from 'react'
import { expect, it, vi } from 'vitest'
import ErrorBoundary from './ErrorBoundary'

it('offers Retry for a render error and remounts the page', () => {
  let broken = true
  function Page() {
    if (broken) throw new Error('Page render failed')
    return <h1>Page ready</h1>
  }

  render(<ErrorBoundary pageId="test"><Page /></ErrorBoundary>, { onCaughtError: vi.fn() })
  expect(screen.getByRole('alert')).toHaveTextContent('Could not open this page.')
  broken = false
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(screen.getByRole('heading', { name: 'Page ready' })).toBeVisible()
})

it('offers Reload when a lazy import rejects and recovers on navigation', async () => {
  const Page = lazy(async () => { throw new TypeError('Failed to fetch dynamically imported module') })
  const { rerender } = render(
    <ErrorBoundary pageId="broken">
      <Suspense fallback="Loading…"><Page /></Suspense>
    </ErrorBoundary>,
    { onCaughtError: vi.fn() },
  )
  expect(await screen.findByRole('button', { name: 'Reload' })).toBeVisible()
  rerender(<ErrorBoundary pageId="working"><h1>Next page</h1></ErrorBoundary>)
  expect(screen.getByRole('heading', { name: 'Next page' })).toBeVisible()
})
