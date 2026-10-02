# MarkdownViewer

A simple viewer for Markdown files. A file window shows a `.md` file rendered; one small toggle button in the title bar switches to the raw Markdown and back.

## The toggle
- A 24 px icon button with the `code` icon, between the save state and Maximize.
- Off (default): the rendered view. On (`aria-pressed="true"`, the icon in `accent-text` on `surface-4`): the raw Markdown in the code editor (see FileWindow), with the Markdown syntax colors.
- Tooltip: "Show raw Markdown (⌘E)" or "Show rendered (⌘E)". Cmd/Ctrl+E toggles from the keyboard while the window is the active file window, also when the focus is outside it.
- The window remembers the last state per file. Edits happen in raw; the rendered view updates when you toggle back.
- Files in a run folder are records: the raw view is read-only too, and the save state says "Read-only".

## Typography (`.wc-md`)
- A 68-character column on `surface-2`.
- `h1` in `heading` (display face), `h2` in `title` with a `hairline` under it, `h3` in `body` 600. Body text in `body` at 1.6 line height.
- Links in `accent-text`, underlined. Inline code in `code-small` on `surface-3`. Code blocks on `surface-1` with a `hairline` border and `radius-control`; they scroll sideways and never wrap.
- Tables: `secondary` size, tabular figures, `hairline` rows, the header in `text-secondary` 600; number columns align right.
- Block quotes: a 3 px `hairline-strong` bar and `text-secondary`. Task lists show read-only check boxes in the accent.
- A small meta line on top in `caption`: who wrote the file (the user, the Assistant, a run), its size and its time.

## Rules
- The Assistant's replies use the same `.wc-md` styles, so a report reads the same in the chat and in a window.
- The viewer shows the file, nothing more: no table of contents, no front-matter editor, no export.
- Links to project files open them in a file window. Links to the web open in a new browser tab.
- HTML in a Markdown file is shown as text, never run.
