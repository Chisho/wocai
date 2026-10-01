# FileWindow

A floating editor window for a code or Markdown file, inside the canvas panel.

## Anatomy
- `radius-panel`, `shadow-window`, `surface-2` body. The 30 px title bar in `surface-3`: the file icon (type color), the path (folder in `text-secondary`, file name in 600), the save state ("Saved", "Edited", "Saving…", "Changed on disk"), then Maximize and Close icon buttons.
- Editor: `code` style (follows the text-size step), the gutter on `surface-1`, the active line `surface-3`, syntax colors from the `syntax-*` tokens.
- Escape leaves maximize. With reduce transparency the title bar stays solid (it is solid already).
- A `.md` file opens rendered, with a raw/viewer toggle in the title bar (see MarkdownViewer).
