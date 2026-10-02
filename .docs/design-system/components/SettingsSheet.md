# SettingsSheet

Settings as a sheet, as in macOS System Settings: a sidebar of sections on the left and the selected section as grouped rows on the right.

## Sections
Appearance, Models, Assistant (the Assistant's model and the app-wide memory), Run defaults, Masking, History. Run defaults, Masking and History are shared settings: a change applies to all users.

## Use
- The sheet floats above `scrim`, `radius-panel`, `shadow-dialog`. Sidebar on `surface-1`, 200 px; the selected section is `accent-fill` with `text-on-accent`.
- The section heading in `heading`; content as FormGroup cards.
- Close with the x button or Escape.
- The bottom of the sidebar shows the signed-in user (initial and email) and a Sign out icon button, so the user can sign out from inside a project.
