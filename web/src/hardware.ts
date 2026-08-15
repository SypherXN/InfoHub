import type { HostSummary } from './api'
import { formatBytes, hostOSLabel, hostState, metricNumber } from './format'

export type HardwareRow = { label: string; value: string }

type HardwareState = {
  cpu_model?: unknown
  cpu_cores?: unknown
  cpu_physical?: unknown
  ram_bytes?: unknown
  disk_bytes?: unknown
  gpu?: unknown
  machine?: unknown
  vendor?: unknown
  virtualization?: unknown
  arch?: unknown
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function asCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null
}

function hardwareState(host: HostSummary): HardwareState {
  const state = hostState(host.latest)
  const raw = state?.hardware
  return raw && typeof raw === 'object' ? (raw as HardwareState) : {}
}

function cpuLine(hw: HardwareState, host: HostSummary): string {
  const model = asText(hw.cpu_model)
  const logical = asCount(hw.cpu_cores) ?? metricNumber(host.latest, 'cpu.count')
  const physical = asCount(hw.cpu_physical)
  let cores = ''
  if (logical != null && physical != null && physical !== logical) {
    cores = `${physical} cores / ${logical} threads`
  } else if (logical != null) {
    cores = logical === 1 ? '1 core' : `${logical} cores`
  }
  if (model && cores) return `${model} · ${cores}`
  return model || cores
}

function machineLine(hw: HardwareState): string {
  const vendor = asText(hw.vendor)
  const product = asText(hw.machine)
  if (vendor && product && !product.toLowerCase().includes(vendor.toLowerCase())) {
    return `${vendor} ${product}`
  }
  return product || vendor
}

export function hardwareRows(host: HostSummary): HardwareRow[] {
  const hw = hardwareState(host)
  const ram = asCount(hw.ram_bytes) ?? metricNumber(host.latest, 'mem.total_bytes')
  const disk = asCount(hw.disk_bytes) ?? metricNumber(host.latest, 'disk.total_bytes')
  const gpu = asText(hw.gpu)
  const virt = asText(hw.virtualization)
  const os = hostOSLabel(host)
  const arch = asText(hw.arch) || host.arch || ''
  const osLine = [os, arch].filter(Boolean).join(' · ')
  const rows: HardwareRow[] = []
  const cpu = cpuLine(hw, host)
  if (cpu) rows.push({ label: 'CPU', value: cpu })
  if (ram != null) rows.push({ label: 'RAM', value: formatBytes(ram) })
  if (gpu) rows.push({ label: 'GPU', value: gpu })
  if (disk != null) rows.push({ label: 'Storage', value: formatBytes(disk) })
  const machine = machineLine(hw)
  if (machine) rows.push({ label: 'Machine', value: machine })
  if (virt) rows.push({ label: 'Hypervisor', value: virt })
  if (osLine) rows.push({ label: 'OS', value: osLine })
  return rows
}
