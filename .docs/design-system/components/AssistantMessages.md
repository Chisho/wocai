# AssistantMessages

The Assistant's conversation: the user's messages in an accent-tinted bubble on the right; the Assistant's replies as plain full-width text; tool calls as compact rows.

## Use
- User: `accent-tint` bubble, `text-primary`, max 85 % wide, right-aligned.
- Assistant: no bubble, `body` at 1.5 line height, so a reply reads like a document. Inline code in `code-small` on `surface-3`. Markdown headings, lists and tables follow the type scale.
- Tool call: a 28 px row with `hairline` border and `radius-node`: an icon, the tool name in mono, the main argument in `text-secondary`, the state on the right (`Running…`, `Done` in `status-success`, `Failed` in `status-danger`), and an expand arrow. Opened, it shows the arguments and result in `code-small` on `surface-1`.
- 12 px between items.
