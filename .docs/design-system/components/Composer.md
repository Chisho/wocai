# Composer

The Assistant's message box, as in a modern chat app: one rounded box with the attachments on top, the text field, and a row of compact controls under it.

## Anatomy
- The box: `surface-2`, `hairline-strong` border, 14 px radius, 8 px padding. With focus, a 2 px `accent-ring` replaces the border.
- **Attachments** (when there are any): capsules with the file icon, the name and a remove (x) button. A project file shows its type icon; an upload shows a generic icon.
- **Text field**: two lines at rest, grows to ten lines, then scrolls. Placeholder "Ask the Assistant".
- **Control row**, left to right:
  - **+ (Add files)**: a menu with "Attach a project file…" (the same as typing @), "Upload from this computer…" and "Open memory".
  - **Model picker**: a compact capsule button with the model name (`secondary`, `text-secondary`) and a chevron. Its menu lists the configured models with their provider (the host of the base URL, for example `api.z.ai`), a check on the current one, and "Manage models…" (opens Settings > Models). It sets the signed-in user's Assistant model, the same value as Settings > Assistant. The models themselves are shared by all users.
  - **Context meter**: a 14 px ring and the percentage of the model's context window that the last request of the last turn used. The window is the one of the model that turn used. With no `context_window`, the meter shows the token count only, with no ring and no warning color; before the first turn, it shows nothing. Its tooltip gives the tokens, the cache hit rate and the cost of the last turn (a dash when the model has no prices). At 80 % and more it turns `status-warning`.
  - **Send**: a 28 px round `accent-fill` button with an up arrow; disabled while the box is empty. During a turn it becomes **Stop** (`text-primary` fill, a square); Esc stops too.

## Keyboard
- Enter sends; Shift+Enter adds a line.
- `@` opens the project-file list above the box; arrow keys and Enter pick a file, which becomes an attachment capsule.
- Drop files on the box to upload them as attachments.

## Rules
- Menus open above the box (`surface-float`, `shadow-menu`).
- While a turn runs, the user can type the next message, but cannot send it until the turn ends.
- Every control has a tooltip and an `aria-label`.
