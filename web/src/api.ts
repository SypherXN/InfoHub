import type { BackupInfo } from './backup'

export type MetricValue = {
  value: number
  unit?: string
  observed_at?: string
}

export type ModuleConfigEntry = {
  id: string
  enabled: boolean
  interval_seconds?: number
  settings?: Record<string, unknown>
}

export type ModuleDataView = {
  schema_version: number
  data: Record<string, unknown>
  quality: string
  error?: string
  observed_at: string
  stale: boolean
}

export type HostSummary = {
  id: string
  hostname: string
  os?: string
  arch?: string
  agent_version?: string
  last_seen_at: string
  stale: boolean
  latest?: Record<string, MetricValue | unknown>
  modules?: ModuleConfigEntry[]
  module_data?: Record<string, ModuleDataView>
}

export type DashboardPage = {
  id: string
  kind: 'core' | 'module'
  title: string
  module_id?: string
  ui_page_id?: string
}

export type Dashboard = {
  generated_at: string
  hosts: HostSummary[]
  pages: DashboardPage[]
  module_data?: Record<string, unknown>
  backup?: BackupInfo
}

export type HistorySample = { observed_at: string; value: number }
export type HistoryResponse = { host_id: string; metric: string; samples: HistorySample[] }

export type HostModuleConfig = {
  host_id: string
  revision: number
  modules: ModuleConfigEntry[]
  installed: Array<{
    id: string
    version: string
    name: string
    ui_page_id: string
    schema_version: number
    description?: string
  }>
}

export type PairingCreateResponse = {
  request_id: string
  claim_token: string
  code: string
  expires_at: string
  poll_after_seconds: number
}

export type PairingPollResponse = {
  status: 'pending' | 'approved' | 'claimed' | 'expired' | 'denied'
  device_id?: string
  credential?: string
  role?: string
}

export type PairingRequestSummary = {
  id: string
  hostname: string
  os?: string
  arch?: string
  status: string
  created_at: string
  expires_at: string
}

export type PairingApproveResponse = {
  request_id: string
  hostname: string
  role: string
  device_id: string
  status: string
}

export type SiteConfigView = {
  path: string
  configured_path: string
  exists: boolean
  config: Record<string, unknown>
  error?: string
}

const tokenKey = 'infohub_token'
const roleKey = 'infohub_role'

export function getToken(): string {
  return localStorage.getItem(tokenKey) || ''
}

export function setAuth(token: string, role: string) {
  localStorage.setItem(tokenKey, token)
  localStorage.setItem(roleKey, role)
}

export function clearAuth() {
  localStorage.removeItem(tokenKey)
  localStorage.removeItem(roleKey)
}

export function getRole(): string {
  return localStorage.getItem(roleKey) || ''
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(`/api/v1${path}`, { ...init, headers })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status}: ${text}`)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const client = {
  dashboard: () => api<Dashboard>('/dashboard'),
  hosts: () => api<{ hosts: HostSummary[] }>('/hosts'),
  history: (hostId: string, metric: string, hours = 24, maxPoints = 96) =>
    api<HistoryResponse>(
      `/hosts/${hostId}/history?metric=${encodeURIComponent(metric)}&hours=${hours}&max_points=${maxPoints}`,
    ),
  getHostModules: (hostId: string) => api<HostModuleConfig>(`/admin/hosts/${hostId}/modules`),
  updateHostModules: (hostId: string, modules: ModuleConfigEntry[]) =>
    api<HostModuleConfig>(`/admin/hosts/${hostId}/modules`, {
      method: 'PUT',
      body: JSON.stringify({ modules }),
    }),
  getSiteConfig: () => api<SiteConfigView>('/admin/site-config'),
  updateSiteConfig: (body: { path?: string; config?: Record<string, unknown> }) =>
    api<SiteConfigView>('/admin/site-config', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  createEnrollmentToken: (role: 'agent' | 'kiosk', label?: string) =>
    api<{ token: string; role: string; expires_at: string }>('/admin/enrollment-tokens', {
      method: 'POST',
      body: JSON.stringify({ role, label, ttl_minutes: 120 }),
    }),
  requestKioskEnrollment: (body: { hostname: string; os: string; arch: string; agent_version: string }) =>
    api<PairingCreateResponse>('/enroll/request', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  pollKioskEnrollment: (requestId: string, claimToken: string) =>
    api<PairingPollResponse>('/enroll/request/poll', {
      method: 'POST',
      body: JSON.stringify({ request_id: requestId, claim_token: claimToken }),
    }),
  listEnrollRequests: () => api<{ requests: PairingRequestSummary[] }>('/admin/enroll-requests'),
  approveEnrollRequest: (code: string) =>
    api<PairingApproveResponse>('/admin/enroll-requests/approve', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
}
