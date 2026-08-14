export type AddressKind = 'hostname' | 'ipv4' | 'ipv6'

export type ParsedAddress = {
  raw: string
  host: string
  port: number | null
  kind: AddressKind
}

export type AddressRow = {
  label: string
  value: string
}

const IPV4 = /^(?:\d{1,3}\.){3}\d{1,3}$/
const TUN_HOST = /\.tun\.ply\.gg$/i

export function parseAddress(raw: string): ParsedAddress | null {
  const text = raw.trim()
  if (!text) return null

  let host = text
  let port: number | null = null

  const v6 = text.match(/^\[([^\]]+)\](?::(\d+))?$/)
  if (v6) {
    host = v6[1]
    port = v6[2] ? Number(v6[2]) : null
    return { raw: text, host, port: Number.isFinite(port) ? port : null, kind: 'ipv6' }
  }

  const colon = text.lastIndexOf(':')
  if (colon > 0 && text.includes('.') && !text.includes('::')) {
    const maybePort = text.slice(colon + 1)
    if (/^\d+$/.test(maybePort)) {
      host = text.slice(0, colon)
      port = Number(maybePort)
    }
  } else if (colon > 0 && text.includes('::')) {
    // unbracketed v6 with port is uncommon; treat as host-only v6
    host = text
  }

  const kind: AddressKind = host.includes(':') ? 'ipv6' : IPV4.test(host) ? 'ipv4' : 'hostname'
  return { raw: text, host, port: Number.isFinite(port) ? port : null, kind }
}

export function formatJoin(host: string, port: number | null, kind: AddressKind): string {
  const wrapped = kind === 'ipv6' ? `[${host}]` : host
  return port != null ? `${wrapped}:${port}` : wrapped
}

function sharedPort(addrs: ParsedAddress[]): number | null {
  for (const addr of addrs) {
    if (addr.port != null) return addr.port
  }
  return null
}

function dedupe(addrs: ParsedAddress[]): ParsedAddress[] {
  const byHost = new Map<string, ParsedAddress>()
  for (const addr of addrs) {
    const key = `${addr.kind}:${addr.host.toLowerCase()}`
    const prev = byHost.get(key)
    if (!prev || (prev.port == null && addr.port != null)) byHost.set(key, addr)
  }
  return [...byHost.values()]
}

/** Join / IPv4 / IPv6 rows for a playit tunnel, with a shared port filled in when missing. */
export function displayAddresses(addresses: string[]): AddressRow[] {
  const parsed = addresses.map(parseAddress).filter((a): a is ParsedAddress => a != null)
  const port = sharedPort(parsed)
  const filled = parsed.map((addr) => (addr.port == null && port != null ? { ...addr, port } : addr))
  const uniq = dedupe(filled)

  const hostnames = uniq.filter((a) => a.kind === 'hostname')
  const tun = hostnames.find((a) => TUN_HOST.test(a.host))
  const join = tun || hostnames[0] || uniq.find((a) => a.kind === 'ipv4') || uniq[0]
  if (!join) return []

  const rows: AddressRow[] = [{ label: 'Join', value: formatJoin(join.host, join.port, join.kind) }]
  const ipv4 = uniq.find((a) => a.kind === 'ipv4')
  if (ipv4 && !(join.kind === 'ipv4' && ipv4.host === join.host)) {
    rows.push({ label: 'IPv4', value: formatJoin(ipv4.host, ipv4.port, 'ipv4') })
  }
  const ipv6 = uniq.find((a) => a.kind === 'ipv6')
  if (ipv6 && !(join.kind === 'ipv6' && ipv6.host === join.host)) {
    rows.push({ label: 'IPv6', value: formatJoin(ipv6.host, ipv6.port, 'ipv6') })
  }
  return rows
}
