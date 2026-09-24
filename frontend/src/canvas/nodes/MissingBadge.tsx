/**
 * The warning treatment for a node whose backing file has vanished from disk
 * (SPEC §12: "the canvas never lies"). `status === 'missing'` only — a
 * pre-run Output's `'placeholder'` status is a legitimate, separate state
 * (SPEC §2) and never renders this badge. `ObjectNode` supplies the dashed,
 * muted border via its own `wocai-node-missing` class on the node's root
 * element (so the whole card gets the treatment, not just this label); this
 * component only owns the textual flag inside it.
 */
export function MissingBadge() {
  return <div className="wocai-node-flag">file missing</div>
}
