import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { client, getRole, getToken, type Dashboard } from './api'
import { dashboardTickKey } from './dashboardTick'
import { buildNavPages } from './nav'
import { lockSwipeAxis, pageSwipeDirection, touchById } from './swipe'
import { resolvePage } from './module-pages/registry'
import HostPage from './module-pages/HostPage'
import PageFallback from './module-pages/PageFallback'
import ErrorBoundary from './ErrorBoundary'
import TapWakeOverlay from './TapWakeOverlay'
import { KioskPairingCard } from './KioskPairing'
import './App.css'

function applyDashboard(
  dash: Dashboard,
  setDashboard: Dispatch<SetStateAction<Dashboard | null>>,
  setSelectedHostId: Dispatch<SetStateAction<string | null>>,
) {
  setDashboard((prev) => (prev && dashboardTickKey(prev) === dashboardTickKey(dash) ? prev : dash))
  setSelectedHostId((id) => id || dash.hosts[0]?.id || null)
}

export default function App() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [streamOffline, setStreamOffline] = useState(false)
  const [pageId, setPageId] = useState('overview')
  const [selectedHostId, setSelectedHostId] = useState<string | null>(null)
  const gesture = useRef<{
    x: number
    y: number
    id: number
    axis: 'h' | 'v' | null
    target: EventTarget | null
  } | null>(null)

  const token = getToken()

  const receiveDashboard = useCallback((dash: Dashboard) => {
    applyDashboard(dash, setDashboard, setSelectedHostId)
    setError(null)
    setStreamOffline(false)
  }, [])

  const refresh = useCallback(async () => {
    if (!token) {
      setError('This tablet is not enrolled yet.')
      return
    }
    try {
      receiveDashboard(await client.dashboard())
    } catch (e) {
      setError(String(e))
    }
  }, [token, receiveDashboard])

  useEffect(() => {
    void refresh()
  }, [refresh])

  useEffect(() => {
    if (!token) return

    const controller = new AbortController()
    let stopped = false
    let pollId: ReturnType<typeof setInterval> | null = null
    let reconnectId: ReturnType<typeof setTimeout> | null = null

    const stopPoll = () => {
      if (pollId != null) {
        clearInterval(pollId)
        pollId = null
      }
    }
    const startPoll = () => {
      if (stopped || pollId != null) return
      setStreamOffline(true)
      pollId = setInterval(() => void refresh(), 30000)
    }

    const connect = async () => {
      if (stopped) return
      try {
        const res = await fetch('/api/v1/dashboard/stream', {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        })
        if (res.ok && res.body) {
          stopPoll()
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
                  receiveDashboard(JSON.parse(data) as Dashboard)
                } catch {
                  /* ignore */
                }
              }
            }
          }
        }
      } catch {
        // Fall back to polling and reconnect below.
      }
      if (!stopped && !controller.signal.aborted) {
        startPoll()
        if (reconnectId != null) clearTimeout(reconnectId)
        reconnectId = setTimeout(() => {
          void connect()
        }, 8000)
      }
    }

    void connect()
    return () => {
      stopped = true
      controller.abort()
      stopPoll()
      if (reconnectId != null) clearTimeout(reconnectId)
    }
  }, [token, refresh, receiveDashboard])

  const pages = useMemo(() => buildNavPages(dashboard?.hosts || []), [dashboard])
  const pagesRef = useRef(pages)
  pagesRef.current = pages
  const pageIdRef = useRef(pageId)
  pageIdRef.current = pageId

  const pageIndex = Math.max(
    0,
    pages.findIndex((p) => p.id === pageId),
  )
  const current = pages[pageIndex] || pages[0]
  const reg = current?.ui_page_id === 'host' ? null : resolvePage(current?.ui_page_id)
  const Page = current?.ui_page_id === 'host' ? HostPage : reg!.component

  const openHost = (id: string) => {
    setSelectedHostId(id)
    setPageId(`host:${id}`)
  }

  useEffect(() => {
    if (current?.host_id) setSelectedHostId(current.host_id)
  }, [current?.host_id])

  useEffect(() => {
    const el = document.querySelector<HTMLElement>('.page-tab.active')
    if (typeof el?.scrollIntoView === 'function') {
      el.scrollIntoView({ inline: 'center', block: 'nearest' })
    }
  }, [pageId])

  const go = useCallback((delta: number) => {
    const list = pagesRef.current
    const idx = Math.max(0, list.findIndex((p) => p.id === pageIdRef.current))
    const next = Math.min(list.length - 1, Math.max(0, idx + delta))
    const id = list[next]?.id
    if (id) setPageId(id)
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) {
        return
      }
      if (e.key === 'ArrowRight') go(1)
      if (e.key === 'ArrowLeft') go(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [go])

  const onTouchStart = (e: React.TouchEvent) => {
    const t = e.changedTouches[0]
    if (!t) return
    gesture.current = { x: t.clientX, y: t.clientY, id: t.identifier, axis: null, target: e.target }
  }
  const onTouchMove = (e: React.TouchEvent) => {
    const start = gesture.current
    if (!start || start.axis) return
    const t = touchById(e.changedTouches, start.id) || touchById(e.touches, start.id)
    if (!t) return
    const axis = lockSwipeAxis(t.clientX - start.x, t.clientY - start.y)
    if (axis) start.axis = axis
  }
  const endGesture = (e: React.TouchEvent) => {
    const start = gesture.current
    if (!start) return
    const t = touchById(e.changedTouches, start.id)
    gesture.current = null
    if (!t) return
    const el = start.target as HTMLElement | null
    if (el?.closest?.('.no-swipe')) return
    const dir = pageSwipeDirection(t.clientX - start.x, t.clientY - start.y, start.axis)
    if (dir === 'left') go(1)
    else if (dir === 'right') go(-1)
  }

  const isAdmin = getRole() === 'admin'

  return (
    <div className="app" onTouchStart={onTouchStart} onTouchMove={onTouchMove} onTouchEnd={endGesture} onTouchCancel={() => { gesture.current = null }}>
      <div className="topbar">
        <button className="brand" type="button" onClick={() => setPageId('overview')}>
          InfoHub
        </button>
        <div className="page-tabs no-swipe" role="tablist" aria-label="Devices">
          {pages.map((p, i) => (
            <button
              key={p.id}
              role="tab"
              aria-selected={i === pageIndex}
              className={i === pageIndex ? 'page-tab active' : 'page-tab'}
              onClick={() => setPageId(p.id)}
            >
              {p.title}
            </button>
          ))}
        </div>
        <div className="nav-btns no-swipe">
          <button className="btn icon" onClick={() => go(-1)} aria-label="Previous">‹</button>
          <button className="btn icon" onClick={() => go(1)} aria-label="Next">›</button>
        </div>
      </div>

      <div className="dashboard-status" role="status" aria-live="polite">
        {dashboard && (error || streamOffline) && (
          <span className="badge warn">
            Offline — showing last data
            {dashboard.generated_at && (
              <> · Last updated: <time dateTime={dashboard.generated_at}>
                {new Date(dashboard.generated_at).toLocaleString(undefined, {
                  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
                })}
              </time></>
            )}
          </span>
        )}
      </div>

      {error && !dashboard && (
        <div className="page">
          <KioskPairingCard />
          <div className="card">
            <strong>Connect the tablet</strong>
            <p className="muted">{error}</p>
            <p className="muted">
              Request enrollment above, then approve the 6-digit code from Settings on an admin device. You can also
              swipe to Settings to paste a token.
            </p>
          </div>
        </div>
      )}

      <ErrorBoundary pageId={current?.id || pageId}>
        <Suspense fallback={<PageFallback />}>
          <Page
            dashboard={dashboard || { generated_at: new Date().toISOString(), hosts: [], pages: [] }}
            hosts={dashboard?.hosts || []}
            selectedHostId={current?.host_id || selectedHostId}
            onSelectHost={setSelectedHostId}
            onOpenHost={openHost}
            adminMode={isAdmin}
          />
        </Suspense>
      </ErrorBoundary>

      <div className="page-label">{current?.title || reg?.title}</div>
      <TapWakeOverlay />
    </div>
  )
}
