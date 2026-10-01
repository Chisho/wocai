# Menu

A floating list of commands: View (the panels), a row's more menu, a select's options.

## Use
- `surface-float` with `blur-float`, `radius-node`, `shadow-menu`, 4 px inner padding, 28 px items.
- Hover `surface-4`; the pressed or keyboard-chosen item is `accent-fill` with `text-on-accent` (as in macOS).
- A check column for toggles, an icon column for commands; never both in one menu.
- Shortcuts on the right in `caption`, `text-tertiary`.
- A destructive item is last, after a separator, in `status-danger`.
- With reduce transparency the menu is solid `surface-2`.

## The consumer provides
`.wc-menu.wc-float[role=menu]` with `.wc-menu-item`, `.wc-menu-sep`, `.wc-menu-label`.

## Keyboard
Arrow keys move, Enter runs, Escape closes and returns focus to the button that opened the menu.
