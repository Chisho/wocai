# IconButton

A square, borderless button with one 16 px Lucide icon, for the toolbar, panel headers, window title bars and row actions.

## Use
- Every icon button has a tooltip (`title`) and an `aria-label`. Name the action, and its object when it helps: "Undo: add stage", "Redo: rename agent".
- A toggle (History, a panel in View) sets `aria-pressed="true"`: `surface-4` with the icon in `accent-text`.
- Row actions in lists and stage rows are 20 px and show only on hover or focus.

## The consumer provides
`<button class="wc-icon-btn wc-focusable" aria-label title>` with an `<i data-icon>`.

## Do not
- Do not use an icon with no label or tooltip.
- Do not color the icon with a type color in a button; type colors mark objects, not actions.
