# ProjectPicker

The first screen after setup: a centered 480 px column on `surface-0`.

## Layout
- "Wocai" in `heading`; the new-project field and the primary "Create project" button.
- **Pinned**: the pinned projects, in the order the user pinned them. Each row: the state dot, the name, the status on the right (see ProjectSwitcher for the wording and colors), and a pin button in `accent-text` that stays visible. Click it to unpin.
- **All projects**: the other projects, newest change first, with a folder icon and the last-change date. A pin button shows on hover and on focus; click it to pin.
- Top right of the window: Settings (gear) and the account button (the user's initial; see AccountMenu).
- The list shows only the signed-in user's projects. Other users' projects never show, not even by name.
- With no pinned project, the Pinned card does not show.

## Rules
- Pins are the user's settings (on the server, like Appearance), not part of a project folder, so a project stays portable.
- Pin and unpin are instant and need no confirmation. They are not project history.
