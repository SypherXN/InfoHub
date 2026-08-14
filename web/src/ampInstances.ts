export type AmpInstanceLike = {
  name?: string
  friendly_name?: string
  module?: string
  running?: boolean
  state?: string
}

/** AMP's Application Deployment Service controller (ADS01), not a game. */
export function isAmpController(inst: AmpInstanceLike): boolean {
  const module = String(inst.module || '').trim().toUpperCase()
  if (module === 'ADS') return true
  for (const raw of [inst.name, inst.friendly_name]) {
    const name = String(raw || '')
      .trim()
      .toUpperCase()
    if (name === 'ADS' || /^ADS\d+$/.test(name)) return true
  }
  return false
}

export function isMinecraftModule(inst: { module?: string; module_display?: string | null }): boolean {
  const blob = `${inst.module || ''} ${inst.module_display || ''}`.toLowerCase()
  return blob.includes('minecraft')
}

/** AMP Memory Usage metrics are in MiB. */
export function formatAmpMemory(
  used: number | null | undefined,
  max: number | null | undefined,
  formatBytes: (n: number | null) => string,
): string {
  if (typeof used !== 'number') return '—'
  const u = formatBytes(used * 1024 * 1024)
  if (typeof max === 'number' && max > 0) return `${u} / ${formatBytes(max * 1024 * 1024)}`
  return u
}

export function gameInstances<T extends AmpInstanceLike>(instances: T[] | undefined | null): T[] {
  return (instances || []).filter((inst) => !isAmpController(inst))
}

function activityRank(inst: AmpInstanceLike): number {
  if (inst.running && inst.state === 'Ready') return 0
  if (inst.running) return 1
  return 2
}

function instanceLabel(inst: AmpInstanceLike): string {
  return String(inst.friendly_name || inst.name || '')
}

export function compareActiveFirst(a: AmpInstanceLike, b: AmpInstanceLike): number {
  const rank = activityRank(a) - activityRank(b)
  if (rank !== 0) return rank
  return instanceLabel(a).localeCompare(instanceLabel(b), undefined, { sensitivity: 'base' })
}

/** Running/ready instances first, then alphabetical. */
export function sortActiveFirst<T extends AmpInstanceLike>(instances: T[]): T[] {
  return [...instances].sort(compareActiveFirst)
}
