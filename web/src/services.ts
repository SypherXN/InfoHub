import type { HostSummary } from './api'
import { hostState } from './format'

export type ServiceUnit = {
  id?: string
  name?: string
  kind?: string
  ok?: boolean
  active?: boolean
  state?: string
  detail?: string
}

export type ServicesInfo = {
  ok?: boolean
  failed_count?: number
  watched_count?: number
  pending_reboot?: boolean
  pending_updates?: number
  units?: ServiceUnit[]
}

export function hostServices(host: HostSummary): ServicesInfo | null {
  const state = hostState(host.latest)
  const raw = state?.services
  if (!raw || typeof raw !== 'object') return null
  return raw as ServicesInfo
}

export function servicesVisible(info: ServicesInfo | null): info is ServicesInfo {
  if (!info) return false
  if (info.pending_reboot) return true
  if ((info.pending_updates ?? 0) > 0) return true
  return (info.units || []).length > 0
}

export function servicesBadge(info: ServicesInfo | null): { label: string; tone: 'ok' | 'warn' | 'error' } | null {
  if (!servicesVisible(info) || !info) return null
  if (info.pending_reboot) return { label: 'Reboot pending', tone: 'warn' }
  const failed = info.failed_count ?? (info.units || []).filter((u) => u.ok === false).length
  if (failed > 0) return { label: `${failed} down`, tone: 'error' }
  if ((info.pending_updates ?? 0) > 0) {
    const n = info.pending_updates as number
    return { label: n === 1 ? '1 update' : `${n} updates`, tone: 'warn' }
  }
  return { label: 'All up', tone: 'ok' }
}

export function failedServiceNames(info: ServicesInfo | null): string[] {
  return (info?.units || []).filter((u) => u.ok === false).map((u) => u.name || u.id || 'service')
}
