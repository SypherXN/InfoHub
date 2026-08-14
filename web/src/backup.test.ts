import { describe, expect, it, vi, afterEach } from 'vitest'
import { backupPhrase } from './backup'

afterEach(() => {
  vi.useRealTimers()
})

describe('backupPhrase', () => {
  it('returns null when the collector omitted backup', () => {
    expect(backupPhrase(undefined)).toBeNull()
  })

  it('labels a missing backup', () => {
    expect(backupPhrase({ found: false, stale: true })).toEqual({
      text: 'No backup',
      short: 'None',
      ok: false,
    })
  })

  it('uses backup age and size when present', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-13T16:00:00Z'))
    expect(
      backupPhrase({
        found: true,
        stale: false,
        newest_at: '2026-08-09T03:31:00Z',
        size_bytes: 393216,
      }),
    ).toEqual({
      text: 'Backup 4d ago · 384.0 KB',
      short: '4d ago',
      ok: true,
    })
  })
})
