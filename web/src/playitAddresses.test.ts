import { describe, expect, it } from 'vitest'
import { displayAddresses, parseAddress } from './playitAddresses'

describe('parseAddress', () => {
  it('splits host and port', () => {
    expect(parseAddress('147.185.221.181:13381')).toEqual({
      raw: '147.185.221.181:13381',
      host: '147.185.221.181',
      port: 13381,
      kind: 'ipv4',
    })
    expect(parseAddress('[2602:fbaf:800::b5]:13381')?.kind).toBe('ipv6')
    expect(parseAddress('[2602:fbaf:800::b5]:13381')?.port).toBe(13381)
    expect(parseAddress('glue-daniel.tun.ply.gg')?.kind).toBe('hostname')
  })
})

describe('displayAddresses', () => {
  it('promotes the tun hostname and fills in a missing port', () => {
    const rows = displayAddresses([
      'glue-daniel.tun.ply.gg',
      '181.ip.gl.ply.gg:13381',
      '147.185.221.181:13381',
      '[2602:fbaf:800::b5]:13381',
      '181.ip.gl.ply.gg',
      '147.185.221.181',
    ])
    expect(rows).toEqual([
      { label: 'Join', value: 'glue-daniel.tun.ply.gg:13381' },
      { label: 'IPv4', value: '147.185.221.181:13381' },
      { label: 'IPv6', value: '[2602:fbaf:800::b5]:13381' },
    ])
  })

  it('keeps a tun hostname that already has a port', () => {
    const rows = displayAddresses([
      'bounce-cds.tun.ply.gg:57454',
      '24.ip.gl.ply.gg:57454',
      '147.185.221.24:57454',
      '[2602:fbaf:800::18]:57454',
      'bounce-cds.tun.ply.gg',
      '24.ip.gl.ply.gg',
      '147.185.221.24',
    ])
    expect(rows[0]).toEqual({ label: 'Join', value: 'bounce-cds.tun.ply.gg:57454' })
    expect(rows.map((r) => r.label)).toEqual(['Join', 'IPv4', 'IPv6'])
  })
})
