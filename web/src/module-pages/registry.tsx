import { lazy, type ComponentType } from 'react'
import type { Dashboard, HostSummary } from '../api'
import OverviewPage from './OverviewPage'
import SettingsPage from './SettingsPage'
import WeatherPage from './WeatherPage'
import CommutePage from './CommutePage'

export type ModulePageProps = {
  dashboard: Dashboard
  hosts: HostSummary[]
  selectedHostId: string | null
  onSelectHost: (id: string) => void
  onOpenHost?: (id: string) => void
  moduleId?: string
  adminMode: boolean
}

export type PageRegistration = {
  uiPageId: string
  title: string
  component: ComponentType<ModulePageProps>
}

const TailscalePage = lazy(() => import('./TailscalePage'))
const SystemPage = lazy(() => import('./SystemPage'))
const FixturePage = lazy(() => import('./FixturePage'))
const RustToolsPage = lazy(() => import('./RustToolsPage'))
const EftToolsPage = lazy(() => import('./EftToolsPage'))
const HomeBotPage = lazy(() => import('./HomeBotPage'))
const AmpPage = lazy(() => import('./AmpPage'))
const PlayitPage = lazy(() => import('./PlayitPage'))
const AmpPlayitPage = lazy(() => import('./AmpPlayitPage'))
const MtaLabPage = lazy(() => import('./MtaLabPage'))
const CyberPowerPage = lazy(() => import('./CyberPowerPage'))
const SpeedtestPage = lazy(() => import('./SpeedtestPage'))
const OciPage = lazy(() => import('./OciPage'))
const KestrelPage = lazy(() => import('./KestrelPage'))
const DeskPage = lazy(() => import('./DeskPage'))
const MinecraftPage = lazy(() => import('./MinecraftPage'))
const AiUsagePage = lazy(() => import('./AiUsagePage'))
const HermesPage = lazy(() => import('./HermesPage'))
const UnsupportedModulePage = lazy(() => import('./UnsupportedModulePage'))

const registry: Record<string, PageRegistration> = {
  overview: { uiPageId: 'overview', title: 'Overview', component: OverviewPage },
  tailscale: { uiPageId: 'tailscale', title: 'Tailscale', component: TailscalePage },
  system: { uiPageId: 'system', title: 'System', component: SystemPage },
  settings: { uiPageId: 'settings', title: 'Settings', component: SettingsPage },
  fixture: { uiPageId: 'fixture', title: 'Fixture', component: FixturePage },
  rusttools: { uiPageId: 'rusttools', title: 'RustTools', component: RustToolsPage },
  efttools: { uiPageId: 'efttools', title: 'EFT Tools', component: EftToolsPage },
  homebot: { uiPageId: 'homebot', title: 'HomeBot', component: HomeBotPage },
  amp: { uiPageId: 'amp', title: 'AMP', component: AmpPage },
  playit: { uiPageId: 'playit', title: 'playit.gg', component: PlayitPage },
  'amp-playit': { uiPageId: 'amp-playit', title: 'Game Access', component: AmpPlayitPage },
  mtalab: { uiPageId: 'mtalab', title: 'MTA Lab', component: MtaLabPage },
  cyberpower: { uiPageId: 'cyberpower', title: 'CyberPower UPS', component: CyberPowerPage },
  weather: { uiPageId: 'weather', title: 'Weather', component: WeatherPage },
  commute: { uiPageId: 'commute', title: 'Commute', component: CommutePage },
  speedtest: { uiPageId: 'speedtest', title: 'Speedtest', component: SpeedtestPage },
  oci: { uiPageId: 'oci', title: 'OCI', component: OciPage },
  kestrel: { uiPageId: 'kestrel', title: 'Kestrel', component: KestrelPage },
  desk: { uiPageId: 'desk', title: 'Desk', component: DeskPage },
  minecraft: { uiPageId: 'minecraft', title: 'Minecraft', component: MinecraftPage },
  aiusage: { uiPageId: 'aiusage', title: 'AI Usage', component: AiUsagePage },
  hermes: { uiPageId: 'hermes', title: 'Hermes', component: HermesPage },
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
