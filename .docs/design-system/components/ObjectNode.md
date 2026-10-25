# ObjectNode

The small canvas nodes: Input, Output and Script. One per file.

## Anatomy
`surface-2`, `hairline`, `radius-node` (9 px). The type icon in its type color (`type-input` file-input, `type-output` file-check, `type-script` file-code), the file name in `body`, and the kind in `caption`, `text-secondary` (for an Output: the run, and a "stale" badge in `status-warning` when the file is stale).

## States
Selected: `accent-ring` border plus a 1 px outer ring. Missing file: dashed `hairline-strong` border on `surface-1` and "File missing" in `status-warning` with its icon.

## Do not
Do not color the node background with the type color.
