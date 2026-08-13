import { useEffect, useRef, useState } from 'react'
import { getTabletDisplayMode, getTapWakeIdleSeconds } from './tabletDisplay'

/** In-app blackout screensaver for default tap-to-wake mode. */
export default function TapWakeOverlay() {
  const [asleep, setAsleep] = useState(false)
  const timer = useRef<number | null>(null)

  useEffect(() => {
    const arm = () => {
      if (getTabletDisplayMode() !== 'tap-wake') {
        setAsleep(false)
        if (timer.current) window.clearTimeout(timer.current)
        return
      }
      if (timer.current) window.clearTimeout(timer.current)
      const ms = getTapWakeIdleSeconds() * 1000
      timer.current = window.setTimeout(() => setAsleep(true), ms)
    }

    const onActivity = () => {
      if (asleep) return
      arm()
    }

    arm()
    const events: Array<keyof WindowEventMap> = [
      'pointerdown',
      'pointermove',
      'keydown',
      'touchstart',
      'wheel',
    ]
    for (const ev of events) window.addEventListener(ev, onActivity, { passive: true })
    const onStorage = () => arm()
    window.addEventListener('storage', onStorage)
    const onVisible = () => {
      if (document.visibilityState === 'visible') arm()
    }
    document.addEventListener('visibilitychange', onVisible)

    return () => {
      if (timer.current) window.clearTimeout(timer.current)
      for (const ev of events) window.removeEventListener(ev, onActivity)
      window.removeEventListener('storage', onStorage)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [asleep])

  if (!asleep) return null

  return (
    <button
      type="button"
      className="tap-wake-overlay"
      aria-label="Tap to wake"
      onClick={() => setAsleep(false)}
      onPointerDown={() => setAsleep(false)}
    >
      <span>Tap to wake</span>
      <span className="muted small">InfoHub</span>
    </button>
  )
}
