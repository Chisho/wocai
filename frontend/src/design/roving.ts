/** The index an arrow key moves a radio group to (SegmentedControl.md:
 *  the arrow keys move the choice, Home and End go to the ends), wrapping at
 *  both ends; null for any other key. */
export function nextIndex(key: string, index: number, length: number): number | null {
  switch (key) {
    case 'ArrowRight':
    case 'ArrowDown':
      return (index + 1) % length
    case 'ArrowLeft':
    case 'ArrowUp':
      return (index - 1 + length) % length
    case 'Home':
      return 0
    case 'End':
      return length - 1
    default:
      return null
  }
}

/**
 * The index an arrow key moves to in a list or a grid of `columns` columns
 * (one column is a vertical list). It does not wrap: a list of up to 1,000
 * items has two ends. Left and Right move only in a grid. Home and End go to
 * the ends. The result is the index itself when the key has no further to
 * go; null for any other key.
 */
export function listIndex(key: string, index: number, length: number, columns: number): number | null {
  const last = length - 1
  switch (key) {
    case 'Home':
      return 0
    case 'End':
      return last
    case 'ArrowDown':
      if (Math.floor(index / columns) === Math.floor(last / columns)) return index
      return Math.min(index + columns, last)
    case 'ArrowUp':
      return index - columns >= 0 ? index - columns : index
    case 'ArrowRight':
      return columns > 1 ? Math.min(index + 1, last) : null
    case 'ArrowLeft':
      return columns > 1 ? Math.max(index - 1, 0) : null
    default:
      return null
  }
}
