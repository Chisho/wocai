import { describe, expect, it } from 'vitest'

import { samePosition } from './positions'

describe('samePosition', () => {
  it('is true only when both x and y match', () => {
    expect(samePosition({ x: 10, y: 20 }, { x: 10, y: 20 })).toBe(true)
    expect(samePosition({ x: 10, y: 20 }, { x: 10, y: 21 })).toBe(false)
    expect(samePosition({ x: 10, y: 20 }, { x: 11, y: 20 })).toBe(false)
  })

  it('is false when the node has no stored position yet', () => {
    expect(samePosition(null, { x: 0, y: 0 })).toBe(false)
  })
})
