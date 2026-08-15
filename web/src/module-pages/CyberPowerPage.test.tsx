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

const never = { times: 'Never', duration: 'None', count: 0 }

describe('CyberPowerPage', () => {
  it('explains USB/PowerPanel setup when nothing is reporting', () => {
    render(<CyberPowerPage {...props([])} />)
    expect(screen.getByText(/PC with the USB cable/)).toBeInTheDocument()
  })

  it('shows PowerPanel battery percent, runtime, hardware, events, and charts', () => {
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
            ident: {
              model: 'CP1500AVRLCD3',
              firmware: 'BF0200AC8213',
              rated_va: 1500,
              rated_watts: 900,
              power_rating: '1500 VA / 900 Watts',
            },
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
            problems: {
              period_days: 7,
              power_outage: never,
              under_voltage: never,
              over_voltage: never,
              invert: never,
              boost: never,
              buck: never,
              regulation: never,
            },
            events: [
              {
                id: 80,
                at: '2026-08-14 12:47:08',
                text: 'Communication with the UPS has been lost',
                tone: 'error',
              },
              {
                id: 0,
                at: '2026-08-12 08:00:00',
                text: 'Utility power failed, transfer to backup mode',
                tone: 'error',
              },
            ],
            series: {
              battery_percent: [
                { t: '08-14 10:00', v: 98 },
                { t: '08-14 12:51', v: 100 },
              ],
              output_voltage: [
                { t: '08-14 10:00', v: 118 },
                { t: '08-14 12:51', v: 122 },
              ],
            },
          },
        },
      },
    })
    render(<CyberPowerPage {...props([h])} />)
    expect(screen.getByText('MT-Desktop')).toBeInTheDocument()
    expect(screen.getByText(/USB HID/)).toBeInTheDocument()
    expect(screen.getAllByText('CP1500AVRLCD3').length).toBeGreaterThan(0)
    expect(screen.getByText('100%')).toBeInTheDocument()
    expect(screen.getByText('24 min.')).toBeInTheDocument()
    expect(screen.getByText('122 V')).toBeInTheDocument()
    expect(screen.getByText(/On line/)).toBeInTheDocument()
    expect(screen.getByText('AC Utility Power')).toBeInTheDocument()
    expect(screen.getByText('Fully Charged')).toBeInTheDocument()
    expect(screen.getByText('37% (334 W)')).toBeInTheDocument()
    expect(screen.getByText('27.8 V')).toBeInTheDocument()
    expect(screen.getByText('Hardware Information')).toBeInTheDocument()
    expect(screen.getByText('BF0200AC8213')).toBeInTheDocument()
    expect(screen.getByText('1500 VA / 900 Watts')).toBeInTheDocument()
    expect(screen.getByText('Power Problem Summary')).toBeInTheDocument()
    expect(screen.getByText('Power outage')).toBeInTheDocument()
    expect(screen.getAllByText('Never').length).toBeGreaterThan(0)
    expect(screen.getByText('Event Logs')).toBeInTheDocument()
    expect(screen.queryByText('Communication with the UPS has been lost')).not.toBeInTheDocument()
    expect(screen.getByText('Utility power failed, transfer to backup mode')).toBeInTheDocument()
    expect(screen.getByText('Battery % (24h)')).toBeInTheDocument()
    expect(screen.getByText('Output V (24h)')).toBeInTheDocument()
    expect(screen.getByText('Load % (7d)')).toBeInTheDocument()
    const charts = screen.getByText('Battery % (24h)')
    const hardware = screen.getByText('Hardware Information')
    expect(charts.compareDocumentPosition(hardware) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(charts.closest('[data-chart-sync]')?.getAttribute('data-chart-sync')).toMatch(/^ups-/)
    expect(charts.closest('[data-chart-sync]')?.className).toMatch(/chart-grid-5/)
    expect(hardware.closest('[data-chart-sync]')).toBeNull()
    expect(screen.queryByText(/BHPPY/)).not.toBeInTheDocument()
  })
})
