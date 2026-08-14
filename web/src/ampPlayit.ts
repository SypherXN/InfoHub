export type AmpPlayitPort = {
  port?: number
}

export type AmpPlayitInstance = {
  id?: string
  name?: string
  friendly_name?: string
  module?: string
  ports?: AmpPlayitPort[]
}

export type AmpPlayitTunnel = {
  id?: string
  name?: string
  local?: string | null
  online?: boolean
}

const MATCH_MIN = 50

export function tunnelLocalPort(local: string | null | undefined): number | null {
  const m = String(local || '').trim().match(/:(\d+)\s*$/)
  if (!m) return null
  const port = Number(m[1])
  return Number.isFinite(port) ? port : null
}

export function instancePorts(inst: AmpPlayitInstance): number[] {
  const out: number[] = []
  const seen = new Set<number>()
  for (const row of inst.ports || []) {
    if (typeof row.port !== 'number' || !Number.isFinite(row.port)) continue
    if (seen.has(row.port)) continue
    seen.add(row.port)
    out.push(row.port)
  }
  return out
}

function norm(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, '')
}

function nameScore(instance: AmpPlayitInstance, tunnel: AmpPlayitTunnel): number {
  const names = [instance.friendly_name, instance.name, instance.module, instance.id]
    .filter(Boolean)
    .map((x) => norm(String(x)))
  const tName = norm(tunnel.name || '')
  let score = 0
  for (const n of names) {
    if (!n || !tName) continue
    if (n === tName) score = Math.max(score, 80)
    else if (n.includes(tName) || tName.includes(n)) score = Math.max(score, 55)
  }
  return score
}

/** Port match wins. Name is only used when the instance has no AMP ports yet. */
export function scoreAmpPlayitMatch(instance: AmpPlayitInstance, tunnel: AmpPlayitTunnel): number {
  const tPort = tunnelLocalPort(tunnel.local)
  const ports = instancePorts(instance)
  if (tPort != null && ports.includes(tPort)) return 100
  if (ports.length > 0 && tPort != null) return 0
  return nameScore(instance, tunnel)
}

export function isAmpPlayitMatch(score: number): boolean {
  return score >= MATCH_MIN
}
