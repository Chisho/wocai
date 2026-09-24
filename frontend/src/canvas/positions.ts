import type { XY } from '../api/types'

/**
 * True when two positions are the same point.
 *
 * Used to skip a no-op `patchNode` call in `onNodeDragStop`: React Flow fires
 * that handler on a plain click too (a click is a zero-distance drag), and an
 * unguarded call would rewrite `canvas.json` byte-for-byte and broadcast a
 * WebSocket event for a mere selection. `a` is the node's last-confirmed
 * position from the store, which is `null` for a node that has never been
 * placed (SPEC: stage nodes and derived Output nodes carry no position at
 * all) — never treat that as a match, since there is nothing yet to compare
 * against.
 */
export function samePosition(a: XY | null, b: XY): boolean {
  return a !== null && a.x === b.x && a.y === b.y
}
