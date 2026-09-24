/**
 * Pure scroll-position math for the turn list (D10): kept out of the
 * component so the "stick to bottom" and "keep position across a prepend"
 * decisions are unit-testable without a real, laid-out DOM (jsdom reports
 * every scroll metric as 0).
 */

/** How close to an edge, in pixels, still counts as "at" it — covers the
 *  subpixel rounding a programmatic scroll can leave behind. */
const EDGE_THRESHOLD_PX = 40

/** Whether the container should be treated as pinned to its bottom edge —
 *  the state a growing turn list auto-scrolls to stay in, and that the user
 *  leaves by scrolling up ("auto-scroll to the newest turn ... unless the
 *  user has scrolled up"). */
export function isPinnedToBottom(scrollTop: number, scrollHeight: number, clientHeight: number): boolean {
  return scrollHeight - (scrollTop + clientHeight) <= EDGE_THRESHOLD_PX
}

/** Whether the container is scrolled close enough to its top edge to load
 *  an older page (D10 Paging A8). */
export function isNearTop(scrollTop: number): boolean {
  return scrollTop <= EDGE_THRESHOLD_PX
}

/** The scrollTop that keeps the same turn under the viewport after older
 *  ones are prepended above it: the container grew taller by exactly the
 *  height the new turns added, so the same offset from the old top must
 *  move down by that amount, or the prepend reads as a jump. */
export function scrollTopAfterPrepend(
  scrollTop: number,
  previousScrollHeight: number,
  nextScrollHeight: number,
): number {
  return scrollTop + (nextScrollHeight - previousScrollHeight)
}
