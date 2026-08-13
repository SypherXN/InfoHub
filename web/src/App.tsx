import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { client, getRole, getToken, type Dashboard } from './api'
import { resolvePage } from './module-pages/registry'
import TapWakeOverlay from './TapWakeOverlay'
import './App.css'

export default function App() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pageIndex, setPageIndex] = useState(0)
  const [selectedHostId, setSelectedHostId] = useState<string | null>(null)
  const touchStartX = useRef<number | null>(null)
  const touchStartTarget = useRef<EventTarget | null>(null)

  const token = getToken()

  const refresh = useCallback(async () => {
    if (!token) {
      setError('Set a kiosk or admin token in Settings (swipe to the last page after loading demo mode), or paste a token below.')
      return
    }
    try {
      const dash = await client.dashboard()
      setDashboard(dash)
      setError(null)
      if (!selectedHostId && dash.hosts[0]) setSelectedHostId(dash.hosts[0].id)
    } catch (e) {
      setError(String(e))
    }
  }, [token, selectedHostId])

  useEffect(() => {
    void refresh()
  }, [refresh])

  useEffect(() => {
    if (!token) return

    const controller = new AbortController()
    ;(async () => {
      try {
        const res = await fetch('/api/v1/dashboard/stream', {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        })
        if (!res.ok || !res.body) return
        const reader = res.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        while (true) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          const chunks = buffer.split('\n\n')
          buffer = chunks.pop() || ''
          for (const chunk of chunks) {
            const lines = chunk.split('\n')
            let event = 'message'
            let data = ''
            for (const line of lines) {
              if (line.startsWith('event:')) event = line.slice(6).trim()
              if (line.startsWith('data:')) data += line.slice(5).trim()
            }
            if (event === 'dashboard' && data) {
              try {
                const dash = JSON.parse(data) as Dashboard
                setDashboard(dash)
                setError(null)
              } catch {
                /* ignore */
              }
            }
          }
        }
      } catch {
        /* stream ended; poll */
      }
    })()

    const poll = setInterval(() => void refresh(), 30000)
    return () => {
      controller.abort()
      clearInterval(poll)
    }
  }, [token, refresh])

  const pages = useMemo(() => {
    if (dashboard?.pages?.length) return dashboard.pages
    return [
      { id: 'overview', kind: 'core' as const, title: 'Overview', ui_page_id: 'overview' },
      { id: 'system', kind: 'core' as const, title: 'System', ui_page_id: 'system' },
      { id: 'settings', kind: 'core' as const, title: 'Settings', ui_page_id: 'settings' },
    ]
  }, [dashboard])

  useEffect(() => {
    if (pageIndex >= pages.length) setPageIndex(Math.max(0, pages.length - 1))
  }, [pages, pageIndex])

  const current = pages[pageIndex]
  const reg = resolvePage(current?.ui_page_id)
  const Page = reg.component

  const go = (delta: number) => {
    setPageIndex((i) => Math.min(pages.length - 1, Math.max(0, i + delta)))
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight') go(1)
      if (e.key === 'ArrowLeft') go(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const onTouchStart = (e: React.TouchEvent) => {
    touchStartX.current = e.changedTouches[0]?.clientX ?? null
    touchStartTarget.current = e.target
  }
  const onTouchEnd = (e: React.TouchEvent) => {
    const start = touchStartX.current
    touchStartX.current = null
    if (start == null) return
    const el = touchStartTarget.current as HTMLElement | null
    if (el?.closest?.('.no-swipe')) return
    const end = e.changedTouches[0]?.clientX ?? start
    const dx = end - start
    if (Math.abs(dx) < 60) return
    if (dx < 0) go(1)
    else go(-1)
  }

  const isAdmin = getRole() === 'admin'

  return (
    <div className="app" onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
      <div className="topbar">
        <div className="brand">InfoHub</div>
        <div className="page-dots">
          {pages.map((p, i) => (
            <button
              key={p.id}
              className={i === pageIndex ? 'dot active' : 'dot'}
              aria-label={p.title}
              onClick={() => setPageIndex(i)}
            />
          ))}
        </div>
        <div className="nav-btns no-swipe">
          <button className="btn icon" onClick={() => go(-1)} aria-label="Previous">‹</button>
          <button className="btn icon" onClick={() => go(1)} aria-label="Next">›</button>
        </div>
      </div>

      {error && !dashboard && (
        <div className="page">
          <div className="card">
            <strong>Connect the tablet</strong>
            <p className="muted">{error}</p>
            <p className="muted">Swipe right for Settings once the shell loads, or set localStorage keys <code>infohub_token</code> / <code>infohub_role</code>.</p>
          </div>
        </div>
      )}

      <Page
        dashboard={dashboard || { generated_at: new Date().toISOString(), hosts: [], pages }}
        hosts={dashboard?.hosts || []}
        selectedHostId={selectedHostId}
        onSelectHost={setSelectedHostId}
        moduleId={current?.module_id}
        adminMode={isAdmin}
      />

      <div className="page-label">{current?.title || reg.title}</div>
      <TapWakeOverlay />
    </div>
  )
}
