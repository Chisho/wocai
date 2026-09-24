import { isImagePath } from '../windows/paths'

/**
 * One attachment (D11, A9): the composer's draft (removable, `onRemove`) and
 * a sent turn's own record (`onOpen`, opens the file in a window through
 * `windowStore`) both use this, never a bespoke rendering of their own. The
 * adapter is text-only, so an image is named to the model, not seen — the
 * chip says so, right on the chip, rather than leaving that to a tooltip
 * nobody hovers.
 */
export function AttachmentChip({ path, onOpen, onRemove }: {
  path: string
  onOpen?: () => void
  onRemove?: () => void
}) {
  const name = path.split('/').pop() || path
  const image = isImagePath(path)
  return (
    <span className={`attachment-chip${image ? ' attachment-chip-image' : ''}`} title={path}>
      {onOpen ? (
        <button type="button" className="attachment-chip-name link" onClick={onOpen}>
          {name}
        </button>
      ) : (
        <span className="attachment-chip-name">{name}</span>
      )}
      {image && <span className="attachment-chip-note">the model sees the file name, not the image</span>}
      {onRemove && (
        <button type="button" className="attachment-chip-remove" aria-label={`Remove ${name}`} onClick={onRemove}>
          ×
        </button>
      )}
    </span>
  )
}
