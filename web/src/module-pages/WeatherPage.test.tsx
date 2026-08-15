import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { HostSummary } from '../api'
import OverviewPage from './OverviewPage'
import { pickWeather, WeatherCard, weatherDayLabel } from './WeatherPage'
import type { ModulePageProps } from './registry'

function host(over: Partial<HostSummary> & Pick<HostSummary, 'id' | 'hostname'>): HostSummary {
  return {
    last_seen_at: new Date().toISOString(),
    stale: false,
    ...over,
  }
}

const weatherView = {
  schema_version: 2,
  quality: 'ok' as const,
  observed_at: new Date().toISOString(),
  stale: false,
  data: {
    label: 'Home',
    temperature_unit: 'fahrenheit',
    wind_speed_unit: 'mph',
    current: {
      temperature: 88,
      feels_like: 94,
      humidity_percent: 62,
      wind_speed: 8,
      wind_direction: 'SE',
      uv_index: 7.2,
      uv_category: 'High',
      summary: 'Partly cloudy',
    },
    today: {
      date: '2026-08-13',
      high: 92,
      low: 78,
      summary: 'Sunny',
      rain_chance_percent: 40,
      rain_chance_high_percent: 40,
      rain_chance_low_percent: 10,
      wind_speed_min: 5,
      wind_speed_max: 18,
    },
    days: [
      {
        date: '2026-08-13',
        high: 92,
        low: 78,
        summary: 'Sunny',
        rain_chance_percent: 40,
        rain_chance_high_percent: 40,
        rain_chance_low_percent: 10,
        wind_speed_min: 5,
        wind_speed_max: 18,
      },
      {
        date: '2026-08-14',
        high: 95,
        low: 80,
        summary: 'Overcast',
        rain_chance_percent: 12,
        rain_chance_high_percent: 12,
        rain_chance_low_percent: 4,
        wind_speed_min: 2,
        wind_speed_max: 14,
        wind_direction: 'S',
        uv_index_max: 7,
        uv_category: 'High',
      },
    ],
    aqi: { us_aqi: 54, category: 'Moderate' },
    alerts: [{ event: 'Heat Advisory', severity: 'Moderate', headline: 'Heat Advisory for Example County' }],
  },
}

const rusttools = host({
  id: 'rt',
  hostname: 'rusttools-a1',
  modules: [{ id: 'weather', enabled: true }, { id: 'rusttools', enabled: true }],
  module_data: { weather: weatherView },
})

function overviewProps(hosts: HostSummary[]): ModulePageProps {
  return {
    dashboard: { generated_at: new Date().toISOString(), hosts, pages: [] },
    hosts,
    selectedHostId: hosts[0]?.id || '',
    onSelectHost: () => {},
    adminMode: false,
  }
}

describe('pickWeather', () => {
  it('uses the enabled weather host, not a disabled one with leftover data', () => {
    const disabled = host({
      id: 'old',
      hostname: 'other',
      modules: [{ id: 'weather', enabled: false }],
      module_data: { weather: weatherView },
    })
    expect(pickWeather([disabled, rusttools])?.host.id).toBe('rt')
    expect(pickWeather([disabled])).toBeNull()
  })
})

describe('WeatherCard / Overview', () => {
  it('shows location label, not the collector hostname', () => {
    render(<WeatherCard hosts={[rusttools]} />)
    expect(screen.getByText('Home')).toBeInTheDocument()
    expect(screen.getByText('Partly cloudy')).toBeInTheDocument()
    expect(screen.getByText('88°F')).toBeInTheDocument()
    expect(screen.getByText('18/5 mph SE')).toBeInTheDocument()
    expect(screen.getByText('40%/10%')).toBeInTheDocument()
    expect(screen.getByText(/Now 8 mph/)).toBeInTheDocument()
    expect(screen.getByText('Rain')).toBeInTheDocument()
    expect(screen.getByText('7')).toBeInTheDocument()
    expect(screen.getByText('High')).toBeInTheDocument()
    expect(screen.getByText('54')).toBeInTheDocument()
    expect(screen.getByText('Moderate')).toBeInTheDocument()
    expect(screen.getByText('Heat Advisory')).toBeInTheDocument()
    expect(screen.getByText('92°F/78°F')).toBeInTheDocument()
    expect(screen.queryByText('Pollen')).not.toBeInTheDocument()
    expect(screen.queryByText('2026-08-13')).not.toBeInTheDocument()
    expect(screen.queryByText('rusttools-a1')).not.toBeInTheDocument()
    expect(screen.getByText('Today')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next day' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Previous day' })).toBeDisabled()
  })

  it('pages to tomorrow without stacking extra days on the card', () => {
    render(<WeatherCard hosts={[rusttools]} />)
    fireEvent.click(screen.getByRole('button', { name: 'Next day' }))
    expect(screen.getByText('Tomorrow')).toBeInTheDocument()
    expect(screen.getByText('Overcast')).toBeInTheDocument()
    expect(screen.getByText('95°F/80°F')).toBeInTheDocument()
    expect(screen.getByText('14/2 mph S')).toBeInTheDocument()
    expect(screen.queryByText('Partly cloudy')).not.toBeInTheDocument()
    expect(screen.queryByText('88°F')).not.toBeInTheDocument()
    expect(screen.queryByText('AQI')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous day' })).toBeEnabled()
  })

  it('labels weekdays after tomorrow', () => {
    expect(weatherDayLabel('2026-08-15', 2)).toBe('Sat')
  })

  it('shows pollen only when the collector returned a reading', () => {
    const withPollen = {
      ...rusttools,
      module_data: {
        weather: {
          ...weatherView,
          data: { ...weatherView.data, pollen: { dominant: 'grass', grains: 12, category: 'Moderate' } },
        },
      },
    }
    render(<WeatherCard hosts={[withPollen]} />)
    expect(screen.getByText('Pollen')).toBeInTheDocument()
    expect(screen.getByText('grass')).toBeInTheDocument()
  })

  it('renders above host cards on Overview when weather is enabled', () => {
    render(<OverviewPage {...overviewProps([rusttools])} />)
    expect(screen.getByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    expect(screen.getByText('Home')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open rusttools-a1' })).toBeInTheDocument()
    const weather = screen.getByText('Home')
    const hostCard = screen.getByRole('button', { name: 'Open rusttools-a1' })
    expect(weather.compareDocumentPosition(hostCard) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('hides attention when nothing is wrong', () => {
    render(<OverviewPage {...overviewProps([rusttools])} />)
    expect(screen.queryByText('Needs attention')).not.toBeInTheDocument()
  })

  it('shows attention above weather when a host is in trouble', () => {
    const bad = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      latest: { 'disk.used_percent': { value: 94 } },
      modules: [{ id: 'weather', enabled: true }],
      module_data: { weather: weatherView },
    })
    render(<OverviewPage {...overviewProps([bad])} />)
    expect(screen.getByText('Needs attention')).toBeInTheDocument()
    expect(screen.getByText('rusttools-a1 disk 94%')).toBeInTheDocument()
    const attention = screen.getByText('Needs attention')
    const weather = screen.getByText('Home')
    expect(attention.compareDocumentPosition(weather) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('hides weather when no host has the module enabled', () => {
    const without = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [{ id: 'weather', enabled: false }],
      module_data: { weather: weatherView },
    })
    render(<OverviewPage {...overviewProps([without])} />)
    expect(screen.queryByText('Home')).not.toBeInTheDocument()
    expect(screen.queryByText('Partly cloudy')).not.toBeInTheDocument()
  })

  it('shows commute beside weather on Overview', () => {
    const withCommute = host({
      id: 'rt',
      hostname: 'rusttools-a1',
      modules: [
        { id: 'weather', enabled: true },
        { id: 'commute', enabled: true },
      ],
      module_data: {
        weather: weatherView,
        commute: {
          schema_version: 1,
          quality: 'ok' as const,
          observed_at: new Date().toISOString(),
          stale: false,
          data: {
            origin_label: 'Home',
            destination_label: 'JSC',
            outbound: { duration_min: 11, summary: 'Broadway' },
          },
        },
      },
    })
    render(<OverviewPage {...overviewProps([withCommute])} />)
    const weather = screen.getByText('Home')
    const commute = screen.getByText('Commute')
    expect(weather.closest('.overview-local')).toBe(commute.closest('.overview-local'))
    expect(weather.compareDocumentPosition(commute) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByText(/Broadway/)).toBeInTheDocument()
    expect(screen.getByText('To JSC')).toBeInTheDocument()
  })
})
