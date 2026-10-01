Wocai is a workbench for one technical user who works for hours at a time. The user drops files onto a canvas, connects them to AI agents, and runs staged workflows that make real files. The interface is a macOS pro app in style "B compact": quiet gray surfaces, rounded panel cards, high density, one accent color. Comfort for the eyes and a clear hierarchy come before a strong first impression.

## Principles

1. **The work is the color.** The interface is gray. Color shows only state (status colors), object type (small marks in type colors) and the user's accent (focus, selection, the running stage, the primary action, links and the active label). Folder icons, the tool lines of the Console and the check boxes of a task list use `text-secondary`, not the accent.
2. **Level shows depth.** Five surface levels, `surface-0` to `surface-4`, make the hierarchy. Only floating parts have a shadow.
3. **Radius shows the level.** Window and panel cards 10 px, the agent node 12 px, small nodes and menus 9 px, controls 6 px, chips are capsules.
4. **Dense, not crowded.** 28 px rows, 24 px controls, a 34 px toolbar, 4 px gaps between cards.
5. **The user chooses.** Light, Dark or Automatic; six accent colors; four text sizes. Every color is a token, so every choice works everywhere.

## Content

- Write in plain, short sentences. Use the active voice and a verb first on every control: "Run", "Create project", "Test connection", "Open in VS Code".
- Use sentence case everywhere. Do not use all-caps labels. Do not put a small label above every heading.
- Name things as the user sees them: agent, stage, input, output, script, run, project. Stage numbers keep their gaps: 10, 20, 30.
- An error says what went wrong and what to do: "Stage 30 failed: token budget used up (50,000 of 50,000 tokens). Raise the budget in the Inspector, then resume."
- A tooltip names the action and its object: "Undo: add stage".
- No emoji. Use the ellipsis character for work in progress: "Running…", "Saving…".
- Numbers (costs, stage numbers, times, sizes) use tabular figures (`.wc-num`, `font-variant-numeric: tabular-nums`).

## Color

- Put the window and the canvas on `surface-0`, panel cards on `surface-1`, nodes, fields and form-group cards on `surface-2`. Use `surface-3` for hover and title bars, `surface-4` for the selected row and segment.
- Floating parts (file windows, menus, dialogs, toasts) use `surface-float` with `blur-float` behind it. With reduce transparency, use `surface-2` and no blur. Never put text on a glass panel over moving content other than these.
- Text: `text-primary` for content, `text-secondary` for paths, hints and meta, `text-tertiary` for time stamps and placeholders. Each one meets 4.5:1 on every surface and every accent tint, in both themes.
- Borders: `hairline` for cards and dividers; `hairline-strong` for fields, the tool-call row and dashed placeholders. Field borders do not meet 3:1; the fill, the label and the focus ring identify a field.
- The accent: `accent-fill` with `text-on-accent` for the primary button and the selected sidebar section (`accent-fill-hover` on hover and press: the six `accent-<name>-fill-hover` tokens, one for each accent in each theme; never `filter: brightness`); `accent-text` for links, the active label and "Running"; `accent-ring` for focus, selection borders and the running-stage ring; `accent-tint` for the user's message bubble and text selection. The four tokens point at the accent the user chose: set `data-accent` on `<html>` (blue, purple, pink, orange, green, graphite).
- Type colors (`type-agent` indigo, `type-stage` teal, `type-input` orange, `type-output` purple, `type-script` green) are for icons and small marks only. Never fill a node, a panel or a button with them.
- Status: `status-success` (finished), `status-danger` (failed), `status-warning` (attention, offline). Running uses the accent. A status color always comes with a shape or a word, so color is never the only signal. The status colors meet 4.5:1, so they also work as text.
- Code: the `syntax-*` tokens, on `surface-2` (the editor) and `surface-3` (the active line).
- Do not write a color value outside the tokens. Do not use gradients, glow or neon.

## Type

- The system font only: `--font-sans` (SF Pro Text, Segoe UI Variable Text), `--font-display` for screen headings (SF Pro Display, Segoe UI Variable Display), `--font-mono` (SF Mono, then Cascadia Code). No web font.
- Five sizes at the default text size: 11 px `caption` (badges, time stamps), 12 px `secondary` (paths, lists, hints), 13 px `body` (body, buttons, fields), 15 px `title` (panel titles, the agent name), 22 px `heading` (screen headings). Weights 400 and 600 only.
- Text size: set `data-text-size` on `<html>` (small, default, large, larger). Components read `--fs-caption`, `--fs-secondary`, `--fs-body`, `--fs-title`, `--fs-heading`, which point at the `text-<step>-<role>` tokens. Canvas nodes and code editors change with them.

## Layout and spacing

- The window (the default layout, see Workspace): the toolbar (`size-toolbar`, 34 px) on `surface-0`, then the panel cards with `space-2` (4 px) gaps. The Inspector on the left, the Canvas in the center with the collapsed Palette in its top-left corner, the Assistant on the right at full height. Under the Inspector and the Canvas: Files on the left and the Console group (Console, Runs, Environment, History) on the right.
- Files is the project's file manager: large tiles, a folder tree, import from this computer or from another project. A file with no node on the canvas has a small `type-input` dot.
- A panel group with one panel shows its title. A group with more panels shows its tabs as a segmented control.
- Rows are `size-row` (28 px). Controls are `size-control` (24 px) in panels, `size-control-large` (28 px) on sheets.
- Padding: `space-5` (12 px) in panels and nodes, `space-6` (16 px) in dialogs and windows, `space-7` (24 px) on sheets.

## Depth, radius and motion

- Shadows only on floating parts: `shadow-window`, `shadow-menu`, `shadow-toast`, `shadow-dialog`. Panel cards and nodes have a hairline and no shadow.
- Radius: `radius-panel` 10 px, `radius-agent` 12 px, `radius-node` 9 px, `radius-control` 6 px, `radius-capsule`.
- Motion: `duration-fast` (150 ms) and `duration-base` (200 ms) with `ease-standard`, only as a response to a user action. Two exceptions show that work is alive: the slow pulse on the running-stage ring (`duration-pulse`) and the Assistant's wiggling spark (`duration-wiggle`, see WorkingIndicator). With reduce motion, neither moves.

## Focus and states

- Every control shows a 2 px `accent-ring` at a 2 px offset on keyboard focus (`.wc-focusable`). Fields replace their border with the ring. The ring meets 3:1 on every surface, in both themes, with every accent. In dark, the ring uses the accent's light text color, because the dark fill is too dim as a ring.
- Hover: one level up (`surface-3`). Pressed or selected: `surface-4`. Disabled: `opacity-disabled`.
- Stage state: a thin ring (not started), the accent ring with a pulse (running), a filled check in `status-success` (done), a filled "!" in `status-danger` (failed).
- A missing backing file: a dashed `hairline-strong` border on `surface-1` and the label "File missing" in `status-warning`. The canvas never hides a missing file.

## Iconography

- Lucide (`lucide-react` in the app), line icons with a 1.5 px stroke, 16 px in toolbars, lists and buttons, 14 px in capsules and tool-call rows.
- Every icon has a text label or a tooltip and an `aria-label`.
- Icons take `text-secondary` by default, the type color for an object's type, and a status color for a state.
- Object icons: agent `bot`, stage `layers`, input `file-input`, output `file-check`, script `file-code`.

## Accessibility

- WCAG AA: 4.5:1 for all text on every surface it sits on, in each theme, with each accent; 3:1 for focus rings, selection and running borders, type-color icons and wires.
- Respect the operating system: `prefers-color-scheme` (Automatic), `prefers-reduced-motion` (no pulse), `prefers-reduced-transparency` (solid floating parts).
- Appearance, accent and text size are kept in the signed-in user's settings on the server.
