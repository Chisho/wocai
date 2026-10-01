# Button

A text button for one clear action: primary (accent fill), secondary (surface-2 with a hairline), plain (accent text, no fill) or destructive (status-danger text).

## Use
- One primary button per panel, dialog or sheet: the action the user came for ("Run", "Save", "Create project").
- Secondary for every other action. Plain for links that act ("Open in VS Code" inside text). Destructive only to delete; put it on the left of a dialog or behind a menu.
- Panels and toolbars use `size-control` (24 px). Sheets (setup, Settings, the project picker, dialogs) add `.lg` for `size-control-large` (28 px).
- Label in sentence case, a verb first. An icon is optional and goes before the label.

## The consumer provides
`<button class="wc-btn [primary|plain|danger] [lg] wc-focusable">`, a label, an optional `<i data-icon>`; `disabled` for the disabled state.

## States
Hover: secondary goes to `surface-3` and `hairline-strong`; primary gets 8 % brighter. Pressed: `surface-4`, primary 8 % darker. Focus: a 2 px `accent-ring` with a 2 px offset. Disabled: `opacity-disabled`.

## Do not
- Do not put two primary buttons side by side.
- Do not use type colors or status-success as a button fill.
