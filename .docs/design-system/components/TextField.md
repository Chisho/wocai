# TextField

A single-line field on `surface-2` with a `hairline-strong` border; also the select button (for example the run select of the Console).

## Use
- Inspector values (an agent's Copilot model is free text), Settings rows, the project-picker "Project name" field, the Copilot check page.
- Placeholder text names an example, in `text-tertiary`. A label always exists: in a form row on the left, or as `aria-label`.
- An error sets `aria-invalid="true"` (a `status-danger` border) and one line under the field that says what to change.
- The select shows the value and a `chevrons-up-down` icon and opens a Menu.

## The consumer provides
`<input class="wc-field [lg]">`, or `<button class="wc-field wc-select">` for a select; the error line as `.wc-field-error`.

## States
Hover: the border goes to `text-tertiary`. Focus: the border is replaced by a 2 px `accent-ring`, no offset. Disabled: `opacity-disabled`.
