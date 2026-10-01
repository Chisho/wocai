# Dialog

A centered sheet above a `scrim` for a decision the user must make now: the undo conflict, Run a script.

## Use
- `surface-float` with blur, `radius-panel`, `shadow-dialog`, 420 px wide, 24 px padding.
- The title in `title` (15 px, 600) says what happened or what will happen. The body in `text-secondary` says why and what each choice does.
- Buttons at the lower right, `lg` size: the safe choice on the left, the primary choice on the right. Escape is the safe choice.
- Focus goes to the primary button when the dialog opens, and stays inside the dialog.
