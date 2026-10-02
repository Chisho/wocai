import { describe, expect, it } from 'vitest'

import { nextIndex } from './roving'

describe('nextIndex', () => {
  it('moves by one and wraps at both ends', () => {
    expect(nextIndex('ArrowRight', 1, 4)).toBe(2)
    expect(nextIndex('ArrowDown', 3, 4)).toBe(0)
    expect(nextIndex('ArrowLeft', 0, 4)).toBe(3)
    expect(nextIndex('ArrowUp', 2, 4)).toBe(1)
  })

  it('Home and End go to the ends; any other key is ignored', () => {
    expect(nextIndex('Home', 2, 4)).toBe(0)
    expect(nextIndex('End', 0, 4)).toBe(3)
    expect(nextIndex('a', 0, 4)).toBeNull()
  })
})
