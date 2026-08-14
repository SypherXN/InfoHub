import { describe, expect, it } from 'vitest'
import { formatOS, hostOSLabel, pickGpuTemp } from './format'

describe('formatOS', () => {
  it('formats Windows and Ubuntu labels', () => {
    expect(formatOS('Microsoft Windows 11 Home', '25H2')).toBe('Windows 11 Home 25H2')
    expect(formatOS('ubuntu', '24.04')).toBe('Ubuntu 24.04')
  })
})

describe('hostOSLabel', () => {
  it('uses platform from host state for OCI Ubuntu', () => {
    expect(
      hostOSLabel({
        os: 'linux',
        arch: 'arm64',
        latest: {
          _state: { platform: 'ubuntu', platform_version: '24.04' },
        },
      }),
    ).toBe('Ubuntu 24.04')
  })
})

describe('pickGpuTemp', () => {
  it('prefers NVIDIA GPU Core over AMD VR SoC', () => {
    const got = pickGpuTemp([
      { key: 'lhm:GPU VR SoC /gpu-amd/0/temperature/4', celsius: 45 },
      { key: 'lhm:GPU Core /gpu-nvidia/0/temperature/0', celsius: 30.4 },
      { key: 'lhm:GPU Memory Junction /gpu-nvidia/0/temperature/3', celsius: 40 },
      { key: 'lhm:Core (Tctl/Tdie) /amdcpu/0/temperature/2', celsius: 51 },
    ])
    expect(got?.key).toContain('GPU Core')
    expect(got?.celsius).toBeCloseTo(30.4)
  })

  it('prefers AMD GPU Core over VR SoC on an APU', () => {
    const got = pickGpuTemp([
      { key: 'lhm:GPU VR SoC /gpu-amd/0/temperature/4', celsius: 62 },
      { key: 'lhm:GPU Core /gpu-amd/0/temperature/0', celsius: 48 },
    ])
    expect(got?.key).toContain('GPU Core /gpu-amd')
    expect(got?.celsius).toBe(48)
  })

  it('uses Intel GPU DTS when that is the only GPU', () => {
    const got = pickGpuTemp([
      { key: 'lhm:CPU Package /intelcpu/0/temperature/0', celsius: 55 },
      { key: 'lhm:GPU DTS /gpu-intel/0/temperature/0', celsius: 42 },
    ])
    expect(got?.key).toContain('GPU DTS')
  })
})
