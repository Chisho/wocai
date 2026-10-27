# AssistantMessages

The Assistant's conversation: the user's messages in an accent-tinted bubble on the right; the Assistant's replies as plain full-width text; tool calls as compact rows.

## Use
- User: `accent-tint` bubble, `text-primary`, max 85 % wide, right-aligned. Its attachments show as capsules under it (see Composer); an image capsule says "the Assistant gets the file's path", and a click opens the file in a file window.
- Assistant: no bubble, `body` at 1.5 line height, so a reply reads like a document. Inline code in `code-small` on `surface-3`. Markdown headings, lists and tables follow the type scale.
- Tool call: a 28 px row with `hairline` border and `radius-node`: an expand arrow, the tool name that Copilot gives (from `wocai/copilot/events.py`), and for a result one word, "ok" or "error". Opened, it shows the arguments or the result (at most 200 characters) in `code-small` on `surface-1`. The steps of a turn fold under one "N steps" line; a live turn shows its last 50 steps.
- The end of a turn: the turn's changelog line, then the footer (see WorkingIndicator, Done).
- 12 px between items.
