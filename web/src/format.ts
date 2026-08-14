import type { HostSummary } from './api'

export function metricNumber(latest: HostSummary['latest'], name: string): number | null {
  const raw = latest?.[name]
  if (!raw || typeof raw !== 'object') return null
  const value = (raw as { value?: unknown }).value
  return typeof value === 'number' ? value : null
}

export function formatBytes(n: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = n
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}

export function formatUptime(seconds: number | null): string {
  if (seconds == null) return '—'
  const s = Math.floor(seconds)
  const d = Math.floor(s / 86400)
  const h = Math.floor((s % 86400) / 3600)
  const m = Math.floor((s % 3600) / 60)
  if (d > 0) return `${d}d ${h}h`
  if (h > 0) return `${h}h ${m}m`
  return `${m}m`
}

export function formatOS(platform?: unknown, version?: unknown): string {
  const p = typeof platform === 'string' ? platform.trim() : ''
  const v = typeof version === 'string' ? version.trim() : ''
  if (!p && !v) return ''
  const name = p.replace(/^Microsoft\s+/i, '')
  if (/^ubuntu$/i.test(name) && v) return `Ubuntu ${v}`
  if (name && v && !name.includes(v)) return `${name} ${v}`
  return name || v
}

function hasAny(k: string, needles: string[]): boolean {
  return needles.some((n) => k.includes(n))
}

export function gpuTempScore(key: string): number {
  const k = key.toLowerCase().replaceAll('\\', '/')
  if (!k) return 0
  if (hasAny(k, ['limit', 'resolution', 'warning temperature', 'critical temperature', 'distance to', 'tjmax'])) {
    return 0
  }
  if (hasAny(k, ['/intelcpu/', '/amdcpu/', '/cpu/', 'thermalzone', 'nvme', '/lpc/', '/memory/', 'dimm'])) {
    return 0
  }

  let hw = 0
  if (hasAny(k, ['/gpu-nvidia/', 'nvidiagpu', 'geforce', 'rtx ', 'gtx '])) hw = 100
  else if (hasAny(k, ['/gpu-amd/', '/atigpu/', 'amdgpu', 'radeon'])) hw = 70
  else if (hasAny(k, ['/gpu-intel/', 'intelgpu', 'intel arc', 'iris xe', 'iris plus'])) hw = 40
  else if (k.includes('gpu')) hw = 25
  if (hw === 0) return 0

  let name = 10
  if (hasAny(k, ['gpu core', 'gpu temperature', 'gpu dts', 'gpu die'])) name = 50
  else if (hasAny(k, ['hot spot', 'hotspot'])) name = 35
  else if (hasAny(k, ['memory junction', 'mem junct'])) name = 8
  else if (hasAny(k, ['vr soc', 'vr mem', 'gpu vr', 'vrm'])) name = 2
  else if (k.includes('gpu') && k.includes('temp')) name = 30
  return hw + name
}

export function pickGpuTemp(
  temps: Array<{ key?: string; celsius?: number }>,
): { key: string; celsius: number } | null {
  let best: { key: string; celsius: number } | null = null
  let bestScore = 0
  for (const t of temps) {
    if (t.celsius == null || !t.key) continue
    const score = gpuTempScore(t.key)
    if (score > bestScore) {
      best = { key: t.key, celsius: t.celsius }
      bestScore = score
    }
  }
  return best
}

export function timeAgo(iso: string): string {
  if (!iso) return 'never'
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return 'unknown'
  const sec = Math.max(0, Math.floor((Date.now() - t) / 1000))
  if (sec < 60) return `${sec}s ago`
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`
  return `${Math.floor(sec / 86400)}d ago`
}

export function hostOSLabel(host: {
  os?: string
  arch?: string
  latest?: HostSummary['latest']
}): string {
  const state = hostState(host.latest)
  const pretty = formatOS(state?.platform, state?.platform_version)
  if (pretty) return pretty
  if (host.os && host.arch) return `${host.os}/${host.arch}`
  return host.os || ''
}

export function hostState(latest: HostSummary['latest']): Record<string, unknown> | null {
  const raw = latest?.['_state']
  if (!raw || typeof raw !== 'object') return null
  return raw as Record<string, unknown>
}
