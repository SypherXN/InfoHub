import type { HostSummary } from './api'
import { hostState } from './format'

export type LatencyTarget = {
  name?: string
  type?: string
  target?: string
  ok?: boolean
  latency_ms?: number | null
  error?: string
}

export type LatencyInfo = {
  ok_count?: number
  fail_count?: number
  avg_latency_ms?: number | null
  max_latency_ms?: number | null
  targets?: LatencyTarget[]
}

export function hostLatency(host: HostSummary): LatencyInfo | null {
  const state = hostState(host.latest)
  const network = state?.network
  if (!network || typeof network !== 'object') return null
  return parseLatency((network as { latency?: unknown }).latency)
}

function parseLatency(raw: unknown): LatencyInfo | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as LatencyInfo
  if (!Array.isArray(o.targets) && o.avg_latency_ms == null && o.ok_count == null) return null
  return o
}

export function formatLatencyMs(ms: number | null | undefined): string {
  if (ms == null || Number.isNaN(ms)) return '—'
  return `${Number(ms).toFixed(0)} ms`
}

export function latencyTargetLine(info: LatencyInfo): string {
  const targets = info.targets || []
  if (targets.length === 0) return ''
  return targets
    .map((t) => {
      const name = t.name || t.target || 'target'
      if (t.ok && t.latency_ms != null) return `${name} ${Number(t.latency_ms).toFixed(0)} ms`
      return `${name} fail`
    })
    .join(' · ')
}
