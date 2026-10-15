# ListRow

A 28 px row for every list in the bottom panels (Runs, Environment, History), menus' content lists and the Settings sidebar.

## Anatomy
A state dot (Runs) or a 16 px icon (files, history, packages), the name in `secondary` size, and on the right the meta in `caption`, `text-tertiary`, tabular figures (cost, duration, time, size).

## States
Hover `surface-3`; selected `surface-4`; row actions (20 px icon buttons) replace nothing and show only on hover or focus; disabled `opacity-disabled`.

## Dots
`success` finished · `running` (accent ring color) · `danger` failed · `warning` attention · `idle` (outline) not started or stopped. A dot always comes with a word in the row or the tooltip; color alone never carries the state.

## Keyboard
A list is one Tab stop: the last focused row, else the selected one, else the first. The arrow keys move between rows (and between the columns of a tile grid), Home and End go to the ends, and the arrows stop at the ends. A list of rows with buttons (Runs) is a `ul` of `li` rows, each with a select button (`aria-current` on the selected one) and its row actions outside it, never a button inside a `role="option"`; the Delete key on a row starts its delete (`aria-keyshortcuts="Delete"`). Row actions that show on hover also show on keyboard focus (`:focus-within`), and with `(hover: none)` they always show.

## The consumer provides
`<ul class="wc-list">` with `<li class="wc-list-row">`: `.wc-dot` or `<i data-icon>`, `.wc-name`, `.wc-meta`, optional `.wc-row-actions`.
