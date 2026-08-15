import type { HistorySample } from './api'

export const HISTORY_CHART_POINTS = 96

export function downsampleHistory(samples: HistorySample[], max: number): HistorySample[] {
  if (samples.length <= max) return samples
  const step = Math.ceil(samples.length / max)
  return samples.filter((_, i) => i % step === 0)
}
