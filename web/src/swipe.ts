/** First movement past slop locks the gesture to horizontal (page) or vertical (scroll). */
export function lockSwipeAxis(dx: number, dy: number, slop = 12): 'h' | 'v' | null {
  if (Math.abs(dx) < slop && Math.abs(dy) < slop) return null
  // Ambiguous diagonals count as scroll so page turns don't steal vertical pans.
  return Math.abs(dx) > Math.abs(dy) * 1.35 ? 'h' : 'v'
}

export function pageSwipeDirection(
  dx: number,
  dy: number,
  axis: 'h' | 'v' | null,
  minDistance = 96,
): 'left' | 'right' | null {
  if (axis !== 'h') return null
  const absX = Math.abs(dx)
  const absY = Math.abs(dy)
  if (absX < minDistance) return null
  if (absY > absX * 0.4) return null
  return dx < 0 ? 'left' : 'right'
}

export function touchById(list: React.TouchList | TouchList, id: number): React.Touch | Touch | null {
  for (let i = 0; i < list.length; i++) {
    if (list[i].identifier === id) return list[i]
  }
  return null
}
