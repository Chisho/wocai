import { describe, expect, it } from 'vitest'

import { listIndex, nextIndex } from './roving'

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

describe('listIndex', () => {
  it('a vertical list moves by one and stops at both ends', () => {
    expect(listIndex('ArrowDown', 1, 5, 1)).toBe(2)
    expect(listIndex('ArrowDown', 4, 5, 1)).toBe(4)
    expect(listIndex('ArrowUp', 0, 5, 1)).toBe(0)
    expect(listIndex('ArrowUp', 3, 5, 1)).toBe(2)
  })

  it('a vertical list leaves Left and Right alone', () => {
    expect(listIndex('ArrowLeft', 2, 5, 1)).toBeNull()
    expect(listIndex('ArrowRight', 2, 5, 1)).toBeNull()
  })

  it('a grid moves by one on a row and by the columns between rows', () => {
    expect(listIndex('ArrowRight', 1, 10, 4)).toBe(2)
    expect(listIndex('ArrowLeft', 0, 10, 4)).toBe(0)
    expect(listIndex('ArrowDown', 1, 10, 4)).toBe(5)
    expect(listIndex('ArrowUp', 5, 10, 4)).toBe(1)
    expect(listIndex('ArrowUp', 2, 10, 4)).toBe(2)
  })

  it('a grid goes to the last item when the row below is short, and stays on the last row', () => {
    expect(listIndex('ArrowDown', 3, 10, 4)).toBe(7)
    expect(listIndex('ArrowDown', 7, 10, 4)).toBe(9)
    expect(listIndex('ArrowDown', 8, 10, 4)).toBe(8)
  })

  it('Home and End go to the ends; any other key is ignored', () => {
    expect(listIndex('Home', 6, 10, 4)).toBe(0)
    expect(listIndex('End', 2, 10, 4)).toBe(9)
    expect(listIndex('a', 0, 10, 4)).toBeNull()
  })
})
