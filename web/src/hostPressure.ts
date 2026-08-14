import type { HostSummary } from './api'
import { formatBytes, metricNumber } from './format'

export type PressureStat = {
  label: string
  value: string
  warn: boolean
  detail?: string
}

const SWAP_SHOW_PERCENT = 5
const SWAP_WARN_PERCENT = 50
const LOAD_SHOW_RATIO = 0.7

export function swapStat(latest: HostSummary['latest']): PressureStat | null {
  const total = metricNumber(latest, 'swap.total_bytes')
  const usedPct = metricNumber(latest, 'swap.used_percent')
  const used = metricNumber(latest, 'swap.used_bytes')
  if (total == null || total <= 0 || usedPct == null) return null
  if (usedPct < SWAP_SHOW_PERCENT) return null
  return {
    label: 'Swap',
    value: `${usedPct.toFixed(0)}%`,
    warn: usedPct >= SWAP_WARN_PERCENT,
    detail: used != null ? `${formatBytes(used)} / ${formatBytes(total)}` : formatBytes(total),
  }
}

export function loadStat(latest: HostSummary['latest']): PressureStat | null {
  const load1 = metricNumber(latest, 'cpu.load1')
  const cores = metricNumber(latest, 'cpu.count')
  if (load1 == null || cores == null || cores <= 0) return null
  if (load1 < LOAD_SHOW_RATIO * cores) return null
  const loadText = load1 >= 10 ? load1.toFixed(0) : load1.toFixed(1)
  return {
    label: 'Load',
    value: `${loadText} / ${cores.toFixed(0)}`,
    warn: load1 >= cores,
  }
}
