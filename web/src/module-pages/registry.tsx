import type { ComponentType } from 'react'
import type { Dashboard, HostSummary } from '../api'
import OverviewPage from './OverviewPage'
import SystemPage from './SystemPage'
import SettingsPage from './SettingsPage'
import FixturePage from './FixturePage'
import RustToolsPage from './RustToolsPage'
import HomeBotPage from './HomeBotPage'
import AmpPage from './AmpPage'
import PlayitPage from './PlayitPage'
import MtaLabPage from './MtaLabPage'
import CyberPowerPage from './CyberPowerPage'
import WeatherPage from './WeatherPage'
import LatencyPage from './LatencyPage'
import SpeedtestPage from './SpeedtestPage'
import AmpPlayitPage from './AmpPlayitPage'
import UnsupportedModulePage from './UnsupportedModulePage'

export type ModulePageProps = {
  dashboard: Dashboard
  hosts: HostSummary[]
  selectedHostId: string | null
  onSelectHost: (id: string) => void
  moduleId?: string
  adminMode: boolean
}

export type PageRegistration = {
  uiPageId: string
  title: string
  component: ComponentType<ModulePageProps>
}

const registry: Record<string, PageRegistration> = {
  overview: { uiPageId: 'overview', title: 'Overview', component: OverviewPage },
  system: { uiPageId: 'system', title: 'System', component: SystemPage },
  settings: { uiPageId: 'settings', title: 'Settings', component: SettingsPage },
  fixture: { uiPageId: 'fixture', title: 'Fixture', component: FixturePage },
  rusttools: { uiPageId: 'rusttools', title: 'RustTools', component: RustToolsPage },
  homebot: { uiPageId: 'homebot', title: 'HomeBot', component: HomeBotPage },
  amp: { uiPageId: 'amp', title: 'AMP', component: AmpPage },
  playit: { uiPageId: 'playit', title: 'playit.gg', component: PlayitPage },
  'amp-playit': { uiPageId: 'amp-playit', title: 'Game Access', component: AmpPlayitPage },
  mtalab: { uiPageId: 'mtalab', title: 'MTA Lab', component: MtaLabPage },
  cyberpower: { uiPageId: 'cyberpower', title: 'CyberPower UPS', component: CyberPowerPage },
  weather: { uiPageId: 'weather', title: 'Weather', component: WeatherPage },
  latency: { uiPageId: 'latency', title: 'Latency', component: LatencyPage },
  speedtest: { uiPageId: 'speedtest', title: 'Speedtest', component: SpeedtestPage },
}

export function resolvePage(uiPageId: string | undefined): PageRegistration {
  if (uiPageId && registry[uiPageId]) return registry[uiPageId]
  return {
    uiPageId: uiPageId || 'unsupported',
    title: 'Unsupported',
    component: UnsupportedModulePage,
  }
}

export function registeredPageIds(): string[] {
  return Object.keys(registry)
}

export default registry
