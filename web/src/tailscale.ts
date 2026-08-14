import type { HostSummary } from './api'
import { formatBytes, hostState } from './format'

export type TailscalePeer = {
  hostname?: string
  dns_name?: string
  os?: string
  online?: boolean
  active?: boolean
  ipv4?: string
  ipv6?: string
  exit_node?: boolean
  relay?: string
  cur_addr?: string
  last_seen?: string
  key_expiry?: string
  rx_bytes?: number
  tx_bytes?: number
  latency_ms?: number
  version?: string
}

export type TailscaleState = {
  available?: boolean
  online?: boolean
  backend_state?: string
  ipv4?: string
  ipv6?: string
  dns_name?: string
  hostname?: string
  os?: string
  tailnet?: string
  magic_dns_suffix?: string
  peer_count?: number
  peer_online_count?: number
  exit_node?: boolean
  relay?: string
  health?: string[]
  error?: string
  version?: string
  key_expiry?: string
  rx_bytes?: number
  tx_bytes?: number
  peers?: TailscalePeer[]
}

export type TailnetNode = {
  key: string
  hostname: string
  dns_name: string
  os: string
  ipv4: string
  ipv6: string
  online: boolean
  active: boolean
  exit_node: boolean
  relay: string
  cur_addr: string
  last_seen: string
  infohub: boolean
  version: string
  key_expiry: string
  rx_bytes?: number
  tx_bytes?: number
  latency_ms?: number
}

function nodeKey(p: { dns_name?: string; hostname?: string; ipv4?: string }): string {
  return (p.dns_name || p.hostname || p.ipv4 || '').trim().toLowerCase().replace(/\.$/, '')
}

export function extractTailscale(host: HostSummary): TailscaleState | null {
  const state = hostState(host.latest)
  const network = state?.network
  if (!network || typeof network !== 'object') return null
  const ts = (network as { tailscale?: TailscaleState }).tailscale
  return ts && typeof ts === 'object' ? ts : null
}

function finite(n: unknown): number | undefined {
  return typeof n === 'number' && Number.isFinite(n) ? n : undefined
}

function trafficTotal(n: { rx_bytes?: number; tx_bytes?: number }): number {
  return (n.rx_bytes ?? 0) + (n.tx_bytes ?? 0)
}

function minLatency(a?: number, b?: number): number | undefined {
  const av = a != null && a > 0 ? a : undefined
  const bv = b != null && b > 0 ? b : undefined
  if (av != null && bv != null) return Math.min(av, bv)
  return av ?? bv
}

function upsert(map: Map<string, TailnetNode>, incoming: TailnetNode) {
  const existing = map.get(incoming.key)
  if (!existing) {
    map.set(incoming.key, incoming)
    return
  }
  const existingSelfTraffic = existing.infohub && trafficTotal(existing) > 0
  const incomingSelfTraffic = incoming.infohub && trafficTotal(incoming) > 0
  const useIncomingTraffic =
    incomingSelfTraffic && !existingSelfTraffic
      ? true
      : existingSelfTraffic && !incomingSelfTraffic
        ? false
        : trafficTotal(incoming) > trafficTotal(existing)
  map.set(incoming.key, {
    key: existing.key,
    hostname: existing.hostname || incoming.hostname,
    dns_name: existing.dns_name || incoming.dns_name,
    os: existing.os || incoming.os,
    ipv4: existing.ipv4 || incoming.ipv4,
    ipv6: existing.ipv6 || incoming.ipv6,
    online: existing.online || incoming.online,
    active: existing.active || incoming.active,
    exit_node: existing.exit_node || incoming.exit_node,
    relay: incoming.relay || existing.relay,
    cur_addr: incoming.cur_addr || existing.cur_addr,
    last_seen: later(existing.last_seen, incoming.last_seen),
    infohub: existing.infohub || incoming.infohub,
    version: existing.version || incoming.version,
    key_expiry: existing.key_expiry || incoming.key_expiry,
    rx_bytes: useIncomingTraffic ? incoming.rx_bytes : existing.rx_bytes,
    tx_bytes: useIncomingTraffic ? incoming.tx_bytes : existing.tx_bytes,
    latency_ms: minLatency(existing.latency_ms, incoming.latency_ms),
  })
}

function later(a: string, b: string): string {
  if (!a) return b
  if (!b) return a
  return a >= b ? a : b
}

function fromPeer(p: TailscalePeer, infohub: boolean): TailnetNode | null {
  const key = nodeKey(p)
  if (!key) return null
  return {
    key,
    hostname: p.hostname || p.dns_name || key,
    dns_name: p.dns_name || '',
    os: p.os || '',
    ipv4: p.ipv4 || '',
    ipv6: p.ipv6 || '',
    online: !!p.online,
    active: !!p.active,
    exit_node: !!p.exit_node,
    relay: p.relay || '',
    cur_addr: p.cur_addr || '',
    last_seen: p.last_seen || '',
    infohub,
    version: p.version || '',
    key_expiry: p.key_expiry || '',
    rx_bytes: finite(p.rx_bytes),
    tx_bytes: finite(p.tx_bytes),
    latency_ms: finite(p.latency_ms),
  }
}

export function mergeTailnetNodes(hosts: HostSummary[]): {
  tailnet: string
  nodes: TailnetNode[]
  online: number
} {
  const map = new Map<string, TailnetNode>()
  let tailnet = ''

  for (const host of hosts) {
    const ts = extractTailscale(host)
    if (!ts) continue
    if (!ts.available && !ts.ipv4 && !(ts.peers || []).length) continue
    if (ts.tailnet && !tailnet) tailnet = String(ts.tailnet)

    const self = fromPeer(
      {
        hostname: ts.hostname || host.hostname,
        dns_name: ts.dns_name,
        os: ts.os || host.os,
        online: ts.online,
        ipv4: ts.ipv4,
        ipv6: ts.ipv6,
        exit_node: ts.exit_node,
        relay: ts.relay,
        version: ts.version,
        key_expiry: ts.key_expiry,
        rx_bytes: ts.rx_bytes,
        tx_bytes: ts.tx_bytes,
      },
      true,
    )
    if (self) upsert(map, self)

    for (const p of ts.peers || []) {
      const node = fromPeer(p, false)
      if (node) upsert(map, node)
    }
  }

  const nodes = [...map.values()].sort((a, b) => {
    if (a.online !== b.online) return a.online ? -1 : 1
    return a.hostname.localeCompare(b.hostname, undefined, { sensitivity: 'base' })
  })
  return { tailnet, nodes, online: nodes.filter((n) => n.online).length }
}

export function tailscalePathLabel(node: TailnetNode): string {
  if (!node.online) return ''
  if (node.active && node.cur_addr) return 'direct'
  if (node.relay) return `via ${node.relay}`
  if (node.cur_addr) return 'direct'
  return ''
}

export function shortTailscaleVersion(version: string): string {
  if (!version) return ''
  const m = version.match(/^(\d+\.\d+(?:\.\d+)?)/)
  return m ? m[1] : version
}

export function keyExpiryInfo(
  iso: string,
  nowMs = Date.now(),
): { label: string; warn: boolean } | null {
  if (!iso) return null
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return null
  const sec = Math.floor((t - nowMs) / 1000)
  if (sec <= 0) return { label: 'expired', warn: true }
  const days = Math.floor(sec / 86400)
  if (days < 1) {
    const hours = Math.max(1, Math.floor(sec / 3600))
    return { label: `${hours}h`, warn: true }
  }
  if (days < 14) return { label: `${days}d`, warn: true }
  return {
    label: new Date(iso).toLocaleDateString(undefined, { month: 'short', year: 'numeric' }),
    warn: false,
  }
}

export function formatLatency(ms?: number): string {
  if (ms == null || !(ms > 0)) return '—'
  return `${Math.round(ms)} ms`
}

export function formatTraffic(rx?: number, tx?: number): string {
  if (rx == null && tx == null) return '—'
  return `↓${formatBytes(rx ?? 0)} ↑${formatBytes(tx ?? 0)}`
}
