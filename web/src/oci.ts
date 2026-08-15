import type { HostSummary, ModuleDataView } from './api'

export type OciReclaimRisk = 'low' | 'possible' | 'likely' | 'stopped' | 'unknown'

export type OciCapRow = {
  used?: number
  cap?: number
  unit?: string
  label?: string
  ok?: boolean
}

export type OciBreach = {
  id?: string
  used?: number
  cap?: number
  unit?: string
  label?: string
}

export type OciInstance = {
  name?: string
  ocid?: string
  state?: string
  shape?: string
  ocpus?: number
  memory_gb?: number
  region?: string
  always_free_shape?: boolean
  reclaim?: {
    risk?: OciReclaimRisk
    cpu_p95?: number | null
    memory_p95?: number | null
    network_percent?: number | null
    payg_exempt?: boolean
  }
}

export type OciData = {
  source?: string
  fetched_at?: string
  auth?: string
  payg?: boolean
  home_region?: string
  staying_free?: boolean | null
  paid_shapes?: string[]
  outside_home_region?: string[]
  cost?: {
    month_usd?: number | null
    currency?: string
    billed?: boolean
    skipped?: boolean
    as_of?: string
    error?: string | null
  }
  approximate?: boolean
  caps?: {
    ok?: boolean
    breaches?: OciBreach[]
    a1_ocpu?: OciCapRow
    a1_gb?: OciCapRow
    e2_micro?: OciCapRow
    block_gb?: OciCapRow
    volume_backups?: OciCapRow
  }
  instances?: OciInstance[]
  reclaim?: {
    worst?: OciReclaimRisk
    payg_exempt?: boolean
    idle_percent?: number
  }
}

export function pickOci(hosts: HostSummary[]): { host: HostSummary; view: ModuleDataView } | null {
  const all = pickOciAll(hosts)
  return all[0] || null
}

export function pickOciAll(hosts: HostSummary[]): Array<{ host: HostSummary; view: ModuleDataView }> {
  const out: Array<{ host: HostSummary; view: ModuleDataView }> = []
  for (const h of hosts) {
    const on = (h.modules || []).some((m) => m.id === 'oci' && m.enabled)
    if (!on) continue
    const view = h.module_data?.oci
    if (view) out.push({ host: h, view })
  }
  return out
}

export function mergeOciData(parts: OciData[]): OciData {
  const instances = parts.flatMap((p) => p.instances || [])
  const capsFrom = parts.find((p) => p.caps)?.caps
  const cap = (key: 'a1_ocpu' | 'a1_gb' | 'e2_micro' | 'block_gb' | 'volume_backups', fallback: number) =>
    capsFrom?.[key]?.cap ?? fallback
  const a1Inst = instances.filter((inst) => /A1/i.test(inst.shape || ''))
  const e2Inst = instances.filter((inst) => inst.shape === 'VM.Standard.E2.1.Micro')
  let a1Ocpu = a1Inst.reduce((s, inst) => s + (inst.ocpus || 0), 0)
  let a1Gb = a1Inst.reduce((s, inst) => s + (inst.memory_gb || 0), 0)
  let e2 = e2Inst.length
  if (a1Inst.length === 0) {
    a1Ocpu = parts.reduce((s, p) => s + (p.caps?.a1_ocpu?.used || 0), 0)
    a1Gb = parts.reduce((s, p) => s + (p.caps?.a1_gb?.used || 0), 0)
  }
  if (e2Inst.length === 0) {
    e2 = parts.reduce((s, p) => s + (p.caps?.e2_micro?.used || 0), 0)
  }
  const paid: string[] = []
  const outside: string[] = []
  for (const inst of instances) {
    if (inst.always_free_shape === false && inst.name) paid.push(inst.name)
  }
  for (const p of parts) {
    paid.push(...(p.paid_shapes || []))
    outside.push(...(p.outside_home_region || []))
  }
  const block = parts.reduce((s, p) => s + (p.caps?.block_gb?.used || 0), 0)
  const backups = parts.reduce((s, p) => s + (p.caps?.volume_backups?.used || 0), 0)
  const row = (used: number, limit: number, unit: string, label: string): OciCapRow => ({
    used,
    cap: limit,
    unit,
    label,
    ok: used <= limit + 1e-6,
  })
  const a1o = row(a1Ocpu, cap('a1_ocpu', 2), 'OCPU', 'Ampere OCPU')
  const a1m = row(a1Gb, cap('a1_gb', 12), 'GB', 'Ampere RAM')
  const e2r = row(e2, cap('e2_micro', 2), 'count', 'E2 Micro VMs')
  const blk = row(block, cap('block_gb', 200), 'GB', 'Block storage')
  const bak = row(backups, cap('volume_backups', 5), 'count', 'Volume backups')
  const breaches: OciBreach[] = [a1o, a1m, e2r, blk, bak]
    .filter((r) => r.ok === false)
    .map((r) => ({ id: r.label, used: r.used, cap: r.cap, unit: r.unit, label: r.label }))
  const worstOrder = ['stopped', 'likely', 'possible', 'unknown', 'low']
  let worst = 'low'
  for (const inst of instances) {
    const risk = inst.reclaim?.risk || 'unknown'
    if (worstOrder.indexOf(risk) < worstOrder.indexOf(worst)) worst = risk
  }
  const approximate = parts.some((p) => p.approximate || p.cost?.skipped)
  const extra = parts.flatMap((p) => p.caps?.breaches || [])
  for (const b of extra) {
    const key = b.label || b.id
    if (!breaches.some((x) => (x.label || x.id) === key)) breaches.push(b)
  }
  const billed = parts.some((p) => p.cost?.billed)
  const costUsd = parts.map((p) => p.cost?.month_usd).find((n) => n != null)
  const inventoryOk = breaches.length === 0 && paid.length === 0 && outside.length === 0
  return {
    source: approximate ? 'oci-local' : 'oci',
    approximate,
    payg: parts.some((p) => p.payg),
    home_region: parts.find((p) => p.home_region)?.home_region,
    cost: {
      month_usd: costUsd ?? null,
      billed,
      skipped: approximate,
      currency: 'USD',
    },
    caps: { ok: breaches.length === 0, breaches, a1_ocpu: a1o, a1_gb: a1m, e2_micro: e2r, block_gb: blk, volume_backups: bak },
    staying_free: approximate ? inventoryOk && !billed : inventoryOk && !billed && costUsd != null,
    paid_shapes: [...new Set(paid)],
    outside_home_region: [...new Set(outside)],
    instances,
    reclaim: { worst: worst as OciReclaimRisk, payg_exempt: parts.some((p) => p.reclaim?.payg_exempt || p.payg) },
  }
}

export function collectOci(hosts: HostSummary[]): {
  host: HostSummary
  data: OciData
  quality: string
  stale: boolean
  observedAt?: string
  errors: string[]
} | null {
  const picked = pickOciAll(hosts)
  if (picked.length === 0) return null
  const data = mergeOciData(picked.map((p) => asOciData(p.view.data)))
  const quality = picked.some((p) => p.view.quality === 'error')
    ? 'error'
    : picked.some((p) => p.view.quality === 'degraded' || p.view.stale)
      ? 'degraded'
      : 'ok'
  const rust = picked.find((p) => /rusttools/i.test(p.host.hostname || '')) || picked[0]
  return {
    host: rust.host,
    data,
    quality,
    stale: picked.some((p) => p.view.stale),
    observedAt: rust.view.observed_at,
    errors: picked.map((p) => p.view.error).filter((e): e is string => !!e),
  }
}

export function asOciData(value: unknown): OciData {
  return value && typeof value === 'object' ? (value as OciData) : {}
}

export function formatUsd(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return '—'
  const abs = Math.abs(n)
  if (abs >= 0.01 || n === 0) return `$${n.toFixed(2)}`
  return `$${n.toFixed(4)}`
}

export function capLine(row?: OciCapRow | null): string {
  if (!row || row.used == null || row.cap == null) return '—'
  const used = Number.isInteger(row.used) ? String(row.used) : row.used.toFixed(row.used >= 10 ? 0 : 1)
  const cap = Number.isInteger(row.cap) ? String(row.cap) : String(row.cap)
  const unit = row.unit && row.unit !== 'count' ? ` ${row.unit}` : ''
  return `${used}/${cap}${unit}`
}

export function ociIsPayg(data?: { payg?: boolean; reclaim?: { payg_exempt?: boolean } } | null): boolean {
  return !!(data?.payg || data?.reclaim?.payg_exempt)
}

export function reclaimLabel(risk?: OciReclaimRisk | string | null): string {
  switch (risk) {
    case 'likely':
      return 'reclaim likely'
    case 'possible':
      return 'reclaim possible'
    case 'stopped':
      return 'stopped'
    case 'unknown':
      return 'not enough samples'
    default:
      return 'reclaim low'
  }
}

export function ociBadge(data: OciData, quality?: string): { label: string; tone: 'ok' | 'warn' | 'error' } {
  if (data.cost?.billed) return { label: 'Billed', tone: 'error' }
  if (quality === 'error' || (data.paid_shapes || []).length > 0) return { label: 'Check', tone: 'error' }
  if (data.staying_free) return { label: data.approximate || data.cost?.skipped ? 'Approx' : 'Free', tone: 'ok' }
  if (data.staying_free === null || data.staying_free === undefined) return { label: 'Cost ?', tone: 'warn' }
  return { label: 'Over cap', tone: 'warn' }
}
