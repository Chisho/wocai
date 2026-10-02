# ProjectSwitcher

The project name in the toolbar is a button. It opens a menu of the signed-in user's pinned projects, each with its status, so the user sees at a glance what runs where and can switch in one click.

## Anatomy
- The button: the project name in `body-strong` and a 12 px `chevron-down` in `text-secondary`. Hover and open: `surface-3`.
- The menu: a Menu, 320 px, `surface-float` with blur, `shadow-menu`. A "Pinned" label, then one 40 px item per pinned project, a separator, and "All projects…" (goes to the project picker).
- Each item: a check for the open project, the state dot, the name in `body`, and one status line in `secondary` under it.

## Status line
Use the most important fact first. One line; it ends with an ellipsis when too long.
- Running: dot `running`, text in `accent-text`: "Running · stage 20 of 3 · 1 min".
- Failed: dot `danger`, text in `status-danger`: "Failed at stage 30 · budget used up · 09:12".
- Finished: dot `success`, `text-secondary`: "Finished · Yesterday 17:48 · $0.118".
- Never run: dot `idle`, `text-secondary`: "No runs yet".
- When the Assistant works in a project, the line says "Assistant is working…".
The status updates live while the menu is open.

## Use
- Click an item to open that project. The open project has the check and does nothing.
- Keyboard: Enter or Space on the name opens the menu; the arrow keys move; Enter opens; Escape closes. "All projects…" has no keyboard shortcut (Shift+Ctrl+O is taken by other software on the user's machine).
- With no pinned project, the menu shows only "All projects…" and a line: "Pin projects in the project list to see them here."
