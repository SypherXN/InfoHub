import type { HostSummary } from './api'
import { hostState } from './format'

export type DiskDrive = {
  name?: string
  model?: string
  media?: string
  health?: string
  smart?: string
  temp_celsius?: number
  wear_percent?: number
  reallocated?: number
  pending?: number
  media_errors?: number
  spare_percent?: number
  power_on_hours?: number
}

export type DiskHealthInfo = {
  ok?: boolean
  count?: number
  source?: string
  drives?: DiskDrive[]
}

export function hostDiskHealth(host: HostSummary): DiskHealthInfo | null {
  const state = hostState(host.latest)
  const raw = state?.disk_health
  if (!raw || typeof raw !== 'object') return null
  return raw as DiskHealthInfo
}

function driveHasHealthSignal(d: DiskDrive): boolean {
  if (d.smart === 'ok' || d.smart === 'failed' || d.smart === 'standby') return true
  if (d.health === 'healthy' || d.health === 'warning' || d.health === 'unhealthy') return true
  if (d.temp_celsius != null || d.wear_percent != null) return true
  if ((d.reallocated ?? 0) > 0 || (d.pending ?? 0) > 0 || (d.media_errors ?? 0) > 0) return true
  return false
}

export function diskHealthVisible(info: DiskHealthInfo | null): info is DiskHealthInfo {
  return !!info && (info.drives || []).some(driveHasHealthSignal)
}

export function diskHealthBadge(info: DiskHealthInfo | null): { label: string; tone: 'ok' | 'warn' | 'error' } | null {
  if (!diskHealthVisible(info) || !info) return null
  const drives = info.drives || []
  if (drives.some(diskIsFailed)) return { label: 'Failing', tone: 'error' }
  if (drives.some(diskIsWarning) || info.ok === false) return { label: 'Watch', tone: 'warn' }
  if (drives.every((d) => d.smart === 'standby')) return { label: 'Standby', tone: 'ok' }
  return { label: 'Healthy', tone: 'ok' }
}

export function diskIsFailed(d: DiskDrive): boolean {
  if (d.health === 'unhealthy' || d.smart === 'failed') return true
  if ((d.wear_percent ?? 0) >= 90) return true
  if ((d.temp_celsius ?? 0) >= 75) return true
  if ((d.reallocated ?? 0) > 0 || (d.pending ?? 0) > 0 || (d.media_errors ?? 0) > 0) return true
  if (d.spare_percent != null && d.spare_percent < 10) return true
  return false
}

export function diskIsWarning(d: DiskDrive): boolean {
  if (diskIsFailed(d)) return false
  if (d.health === 'warning') return true
  if ((d.wear_percent ?? 0) >= 80) return true
  if ((d.temp_celsius ?? 0) >= 65) return true
  return false
}

export function diskLine(d: DiskDrive): string {
  const bits: string[] = []
  if (d.media) bits.push(d.media)
  if (d.temp_celsius != null) bits.push(`${Math.round(d.temp_celsius)}°C`)
  if (d.wear_percent != null && d.wear_percent > 0) bits.push(`${Math.round(d.wear_percent)}% wear`)
  if (d.smart === 'standby') bits.push('standby')
  else if (d.smart === 'unavailable') bits.push('no SMART')
  else if (d.smart === 'failed') bits.push('SMART fail')
  if ((d.reallocated ?? 0) > 0) bits.push(`${d.reallocated} reallocated`)
  if ((d.pending ?? 0) > 0) bits.push(`${d.pending} pending`)
  return bits.join(' · ')
}
