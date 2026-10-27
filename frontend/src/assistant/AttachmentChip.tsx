import { File as FileIcon, Image as ImageIcon, X } from 'lucide-react'

import { isImagePath } from '../windows/paths'

/**
 * One attachment as a capsule (D11, Composer.md): the draft of the message
 * box (`onRemove`) and the record of a sent turn (`onOpen` opens the file in
 * a window). The Assistant's prompt names each attachment by its path
 * (`assistant/prompt.py`), and the capsule of an image says only that.
 *
 * Open question, for the probe of Copilot CLI (`probe-copilot.ps1`): can
 * Copilot open an image of the project with its own tools, and does the
 * model then see the image? Until the probe answers, the note makes no
 * statement about what the model sees.
 */
export function AttachmentChip({ path, onOpen, onRemove }: { path: string; onOpen?: () => void; onRemove?: () => void }) {
  const name = path.split('/').pop() || path
  const image = isImagePath(path)
  const Icon = image ? ImageIcon : FileIcon
  return (
    <span className="wc-capsule" title={path}>
      <Icon className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      {onOpen ? (
        <button type="button" className="wc-capsule-name" onClick={onOpen}>
          {name}
        </button>
      ) : (
        <span className="wc-capsule-name">{name}</span>
      )}
      {image && <span className="wc-capsule-note">the Assistant gets the file&apos;s path</span>}
      {onRemove && (
        <button type="button" className="wc-chip-x" aria-label={`Remove ${name}`} title={`Remove ${name}`} onClick={onRemove}>
          <X className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
      )}
    </span>
  )
}
