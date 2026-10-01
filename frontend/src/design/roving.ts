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
