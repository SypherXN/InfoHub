import { describe, expect, it } from 'vitest'
import { hardwareRows } from './hardware'
import type { HostSummary } from './api'

function host(over: Partial<HostSummary> = {}): HostSummary {
  return {
    id: 'h1',
    hostname: 'box',
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

describe('hardwareRows', () => {
  it('lists CPU, RAM, GPU, and storage from agent hardware state', () => {
    const rows = hardwareRows(
      host({
        arch: 'amd64',
        os: 'windows',
        latest: {
          'cpu.count': { value: 16 },
          'mem.total_bytes': { value: 32 * 1024 ** 3 },
          'disk.total_bytes': { value: 1024 ** 4 },
          _state: {
            platform: 'Microsoft Windows 11 Pro',
            platform_version: '10.0.22631',
            hardware: {
              cpu_model: 'AMD Ryzen 9 7950X',
              cpu_cores: 32,
              cpu_physical: 16,
              ram_bytes: 32 * 1024 ** 3,
              disk_bytes: 2 * 1024 ** 3,
              gpu: 'NVIDIA GeForce RTX 4070 SUPER',
              vendor: 'ASUS',
              machine: 'ROG Strix',
              arch: 'amd64',
            },
          },
        },
      }),
    )
    expect(rows).toEqual([
      { label: 'CPU', value: 'AMD Ryzen 9 7950X · 16 cores / 32 threads' },
      { label: 'RAM', value: '32.0 GB' },
      { label: 'GPU', value: 'NVIDIA GeForce RTX 4070 SUPER' },
      { label: 'Storage', value: '2.0 GB' },
      { label: 'Machine', value: 'ASUS ROG Strix' },
      { label: 'OS', value: 'Windows 11 Pro 10.0.22631 · amd64' },
    ])
  })

  it('falls back to existing metrics when hardware state is missing', () => {
    const rows = hardwareRows(
      host({
        arch: 'arm64',
        latest: {
          'cpu.count': { value: 4 },
          'mem.total_bytes': { value: 12 * 1024 ** 3 },
          'disk.total_bytes': { value: 45 * 1024 ** 3 },
          _state: { platform: 'ubuntu', platform_version: '24.04' },
        },
      }),
    )
    expect(rows.map((r) => r.label)).toEqual(['CPU', 'RAM', 'Storage', 'OS'])
    expect(rows.find((r) => r.label === 'CPU')?.value).toBe('4 cores')
    expect(rows.find((r) => r.label === 'OS')?.value).toBe('Ubuntu 24.04 · arm64')
    expect(rows.find((r) => r.label === 'GPU')).toBeUndefined()
  })
})
