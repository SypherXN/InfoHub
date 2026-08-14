import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import type { ModulePageProps } from './registry'
import CyberPowerPage from './CyberPowerPage'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

function props(hosts: HostSummary[]): ModulePageProps {
  return {
    dashboard: { generated_at: new Date().toISOString(), hosts, pages: [] },
    hosts,
    selectedHostId: hosts[0]?.id || null,
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('CyberPowerPage', () => {
  it('explains USB/PowerPanel setup when nothing is reporting', () => {
    render(<CyberPowerPage {...props([])} />)
    expect(screen.getByText(/PC with the USB cable/)).toBeInTheDocument()
  })

  it('shows PowerPanel battery percent, runtime, and on-line status', () => {
    const h = host({
      id: 'desk',
      hostname: 'MT-Desktop',
      modules: [{ id: 'cyberpower', enabled: true }],
      module_data: {
        cyberpower: {
          schema_version: 1,
          quality: 'ok',
          observed_at: new Date().toISOString(),
          stale: false,
          data: {
            source: 'powerpanel',
            host: 'USB / PowerPanel',
            ident: { model: 'CP1500AVRLCD3', rated_va: 1500, rated_watts: 900 },
            hid: true,
            status: {
              on_line: true,
              on_battery: false,
              output: 'on_line',
              power_source_label: 'AC Utility Power',
              input_condition: 'Normal',
              output_condition: 'Normal',
              battery_detail: 'Fully Charged',
              hardware: 'Normal',
            },
            battery: { capacity_percent: 100, runtime_minutes: 24, voltage: 27.8 },
            input: { voltage: 122, status: 'Normal' },
            output: { voltage: 122, load_percent: 37, watts: 334 },
          },
        },
      },
    })
    render(<CyberPowerPage {...props([h])} />)
    expect(screen.getByText('MT-Desktop')).toBeInTheDocument()
    expect(screen.getByText(/USB HID/)).toBeInTheDocument()
    expect(screen.getByText(/CP1500AVRLCD3/)).toBeInTheDocument()
    expect(screen.getByText('100%')).toBeInTheDocument()
    expect(screen.getByText('24m')).toBeInTheDocument()
    expect(screen.getByText('122 V')).toBeInTheDocument()
    expect(screen.getByText(/On line/)).toBeInTheDocument()
    expect(screen.getByText('AC Utility Power')).toBeInTheDocument()
    expect(screen.getByText('Fully Charged')).toBeInTheDocument()
    expect(screen.getByText('37% (334 W)')).toBeInTheDocument()
    expect(screen.getByText('27.8 V')).toBeInTheDocument()
  })
})
