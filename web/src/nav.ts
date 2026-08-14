import type { HostSummary } from './api'
import { resolvePage } from './module-pages/registry'

export type NavPage = {
  id: string
  kind: 'core' | 'host'
  title: string
  ui_page_id: string
  host_id?: string
}

export type HostInnerTab = {
  id: string
  title: string
  ui_page_id: string
  module_id?: string
}

export function buildNavPages(hosts: HostSummary[]): NavPage[] {
  const pages: NavPage[] = [
    { id: 'overview', kind: 'core', title: 'Overview', ui_page_id: 'overview' },
    { id: 'tailscale', kind: 'core', title: 'Tailscale', ui_page_id: 'tailscale' },
  ]
  if (hosts.some((h) => (h.modules || []).some((m) => m.id === 'oci' && m.enabled))) {
    pages.push({ id: 'oci', kind: 'core', title: 'OCI', ui_page_id: 'oci' })
  }
  pages.push(
    ...hosts.map((h) => ({
      id: `host:${h.id}`,
      kind: 'host' as const,
      title: h.hostname || 'Host',
      ui_page_id: 'host',
      host_id: h.id,
    })),
    { id: 'settings', kind: 'core', title: 'Settings', ui_page_id: 'settings' },
  )
  return pages
}

export function hostInnerTabs(host: HostSummary): HostInnerTab[] {
  const tabs: HostInnerTab[] = [{ id: 'system', title: 'System', ui_page_id: 'system' }]
  const enabled = [...new Set((host.modules || []).filter((m) => m.enabled).map((m) => m.id))]
  enabled.sort((a, b) => moduleTitle(a).localeCompare(moduleTitle(b)))
  for (const id of enabled) {
    if (id === 'speedtest' || id === 'weather' || id === 'commute' || id === 'oci') continue
    tabs.push({
      id: `module:${id}`,
      title: moduleTitle(id),
      ui_page_id: id,
      module_id: id,
    })
  }
  if (enabled.includes('amp') && enabled.includes('playit')) {
    tabs.push({ id: 'amp-playit', title: 'Game Access', ui_page_id: 'amp-playit' })
  }
  return tabs
}

function moduleTitle(id: string): string {
  const page = resolvePage(id)
  return page.title === 'Unsupported' ? id : page.title
}
