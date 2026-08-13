export type TabletDisplayMode = 'tap-wake' | 'fully-kiosk'

const MODE_KEY = 'infohub_tablet_display_mode'
const IDLE_KEY = 'infohub_tap_wake_idle_seconds'

export function getTabletDisplayMode(): TabletDisplayMode {
  const raw = localStorage.getItem(MODE_KEY)
  return raw === 'fully-kiosk' ? 'fully-kiosk' : 'tap-wake'
}

export function setTabletDisplayMode(mode: TabletDisplayMode) {
  localStorage.setItem(MODE_KEY, mode)
}

/** Idle seconds before PWA blackout screensaver. Default 5 minutes. */
export function getTapWakeIdleSeconds(): number {
  const raw = Number(localStorage.getItem(IDLE_KEY))
  if (!Number.isFinite(raw) || raw < 30) return 300
  return Math.min(raw, 3600)
}

export function setTapWakeIdleSeconds(seconds: number) {
  localStorage.setItem(IDLE_KEY, String(Math.max(30, Math.min(3600, Math.floor(seconds)))))
}
