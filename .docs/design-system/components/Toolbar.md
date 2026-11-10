# Toolbar

The 34 px project toolbar. It sits on the window surface (`surface-0`), not in a card.

## Layout
- Left: "Projects" (back arrow, plain button in `text-secondary`), a separator, the project name in `body-strong` with a small chevron. The name is a button: it opens the project switcher (see ProjectSwitcher).
- Right, in this order: the sandbox mode, the connection state, Open in VS Code, a separator, Undo, Redo, History, a separator, View (the panels menu), Settings.

## Connection state
- Connected: only an 8 px `status-success` dot with the tooltip "Connected".
- Not normal: the dot in `status-warning` and the word ("Connecting", "Offline · reconnecting").

## Sandbox mode
- "Sandbox on": a shield-check icon and the words in `text-secondary`.
- "Sandbox off": a shield-off icon and the words in `status-warning`.
- The tooltip says what the mode does, and names the Copilot CLI version that the app observed, when it has one. Nothing shows until `GET /api/runtime` has loaded. The app reads `GET /api/runtime` again when a run or an Assistant turn ends, so a new version shows without a reload of the page.

## Undo and Redo
The tooltip names the action: "Undo: add stage". With nothing to undo, the button is disabled and the tooltip says "Nothing to undo".

## The consumer provides
`.wc-toolbar` with `.wc-spacer` between the left and right groups.
