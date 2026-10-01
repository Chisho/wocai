# Toast

A short message in the lower right after something happened: a run finished or failed, a save failed, the connection dropped.

## Use
- `surface-float` with blur, `radius-node`, `shadow-toast`, 320 px wide, stacked from the bottom with 8 px gaps.
- An icon in the status color (`status-success`, `status-danger`, `status-warning`) and a title in `body`. A second line in `text-secondary` says what to do next.
- Success toasts close after 5 s. Errors stay until closed. Hover stops the timer.
- Errors use `role="alert"`; the rest `role="status"`.

## Do not
- Do not tint the whole toast with a status color.
- Do not use a toast for a question; use a Dialog.
