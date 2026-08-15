import { Suspense, useEffect, useMemo, useState } from 'react'
import { hostInnerTabs } from '../nav'
import { resolvePage, type ModulePageProps } from './registry'
import PageFallback from './PageFallback'

export default function HostPage(props: ModulePageProps) {
  const { hosts, selectedHostId } = props
  const host = hosts.find((h) => h.id === selectedHostId) || hosts[0]
  const tabs = useMemo(() => (host ? hostInnerTabs(host) : []), [host])
  const [tabId, setTabId] = useState(tabs[0]?.id || 'system')

  useEffect(() => {
    if (!tabs.some((t) => t.id === tabId) && tabs[0]) setTabId(tabs[0].id)
  }, [tabs, tabId])

  if (!host) {
    return (
      <div className="page">
        <header className="page-header">
          <h1>Host</h1>
        </header>
        <div className="card empty">This host is no longer enrolled</div>
      </div>
    )
  }

  const tab = tabs.find((t) => t.id === tabId) || tabs[0]
  const Inner = resolvePage(tab?.ui_page_id).component

  return (
    <div className="host-shell">
      <div className="host-module-tabs no-swipe" role="tablist" aria-label={`${host.hostname} modules`}>
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={t.id === tab.id}
            className={t.id === tab.id ? 'chip active' : 'chip'}
            onClick={() => setTabId(t.id)}
          >
            {t.title}
          </button>
        ))}
      </div>
      <Suspense fallback={<PageFallback />}>
        <Inner
          {...props}
          hosts={[host]}
          selectedHostId={host.id}
          moduleId={tab?.module_id}
        />
      </Suspense>
    </div>
  )
}
