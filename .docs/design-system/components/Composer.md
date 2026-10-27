# Composer

The Assistant's message box, as in a modern chat app: one rounded box with the attachments on top, the text field, and a row of compact controls under it.

## Anatomy
- The box: `surface-2`, `hairline-strong` border, 14 px radius, 8 px padding. With focus, a 2 px `accent-ring` replaces the border.
- **Attachments** (when there are any, at most 20): capsules with the file icon, the name and a remove (x) button. An image shows the image icon and the note "the Assistant gets the file's path" (`frontend/src/assistant/AttachmentChip.tsx`): Copilot gets the path of the file, not the image. The probe decides if this note changes (`.docs/copilot-connection.md`, item 19.18).
- **Text field**: two lines at rest, grows to ten lines, then scrolls. Placeholder "Ask the Assistant".
- **Control row**, left to right:
  - **+ (Add files)**: a menu with "Attach a project file…" (the same as typing @) and "Upload from this computer…". An upload becomes an Input node and an attachment.
  - **Send**: a 28 px round `accent-fill` button with an up arrow; disabled while the box is empty. During a turn it becomes **Stop** (`text-primary` fill, a square); Esc stops too.

## Keyboard
- Enter sends; Shift+Enter adds a line.
- `@` opens the project-file list above the box; arrow keys and Enter pick a file, which becomes an attachment capsule.
- Drop files on the box to upload them as attachments.

## Rules
- Menus open above the box (`surface-float`, `shadow-menu`).
- While a turn runs, the user can type the next message, but cannot send it until the turn ends.
- Every control has a tooltip and an `aria-label`.
- The box has no model picker and no context meter. The Assistant's Copilot model is in Settings > Copilot, and Copilot reports no token count and no cost.
