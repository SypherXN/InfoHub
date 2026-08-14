import { describe, expect, it } from 'vitest'
import { isAmpPlayitMatch, scoreAmpPlayitMatch, tunnelLocalPort } from './ampPlayit'

describe('amp playit port matching', () => {
  const palworld = {
    friendly_name: 'PalWorld',
    name: 'PalWorld01',
    ports: [{ port: 57454 }, { port: 8212 }],
  }
  const meatball = {
    friendly_name: 'Meatballcraft',
    name: 'Meatballcraft01',
    module: 'Minecraft',
    ports: [{ port: 25566 }],
  }
  const palTunnel = { name: 'Palworld', local: '192.168.1.90:57454' }
  const mcTunnel = { name: 'Palworld', local: '127.0.0.1:25566' }

  it('reads the local bind port', () => {
    expect(tunnelLocalPort('192.168.1.90:57454')).toBe(57454)
    expect(tunnelLocalPort('[::1]:25565')).toBe(25565)
    expect(tunnelLocalPort('no-port')).toBeNull()
  })

  it('matches by AMP game port, not tunnel name', () => {
    expect(scoreAmpPlayitMatch(palworld, palTunnel)).toBe(100)
    expect(scoreAmpPlayitMatch(palworld, mcTunnel)).toBe(0)
    expect(scoreAmpPlayitMatch(meatball, mcTunnel)).toBe(100)
    expect(isAmpPlayitMatch(scoreAmpPlayitMatch(palworld, mcTunnel))).toBe(false)
  })

  it('falls back to name only when the instance has no ports', () => {
    const unnamed = { friendly_name: 'PalWorld', name: 'PalWorld01' }
    expect(scoreAmpPlayitMatch(unnamed, palTunnel)).toBeGreaterThanOrEqual(50)
    expect(scoreAmpPlayitMatch(unnamed, { name: 'SomethingElse', local: '10.0.0.1:9' })).toBe(0)
  })
})
