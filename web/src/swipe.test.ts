import { describe, expect, it } from 'vitest'
import { lockSwipeAxis, pageSwipeDirection } from './swipe'

describe('lockSwipeAxis', () => {
  it('ignores movement inside the slop', () => {
    expect(lockSwipeAxis(8, 4)).toBeNull()
  })

  it('locks vertical for mostly-vertical or diagonal pans', () => {
    expect(lockSwipeAxis(20, 80)).toBe('v')
    expect(lockSwipeAxis(30, 28)).toBe('v')
  })

  it('locks horizontal only when clearly sideways', () => {
    expect(lockSwipeAxis(80, 10)).toBe('h')
  })
})

describe('pageSwipeDirection', () => {
  it('does not turn the page for a vertical scroll with sideways drift', () => {
    expect(pageSwipeDirection(70, 180, 'v')).toBeNull()
    expect(pageSwipeDirection(70, 180, null)).toBeNull()
  })

  it('requires a long, mostly-horizontal gesture', () => {
    expect(pageSwipeDirection(-50, 5, 'h')).toBeNull()
    expect(pageSwipeDirection(-100, 8, 'h')).toBe('left')
    expect(pageSwipeDirection(120, 10, 'h')).toBe('right')
    expect(pageSwipeDirection(-120, 80, 'h')).toBeNull()
  })
})
