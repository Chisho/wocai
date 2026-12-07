# SettingsSheet

Settings as a sheet, as in macOS System Settings: a sidebar of sections on the left and the selected section as grouped rows on the right.

## Sections
Appearance, Copilot (the path to Copilot CLI, the model for agents, the model for the Assistant, the stage and turn time limits, "Check Copilot", and the sign-in panel of FirstRunSetup.md), Scripts (the script time limit and the output cap; in mode off only: in sandbox mode, and until `GET /api/runtime` has loaded, it is not in the sidebar), History (the four caps). Copilot, Scripts and History are shared settings in `app.json`; Appearance is the user's own.

## Use
- The sheet floats above `scrim`, `radius-panel`, `shadow-dialog`. Sidebar on `surface-1`, 200 px; the selected section is `accent-fill` with `text-on-accent`.
- The section heading in `heading`; content as FormGroup cards.
- Close with the x button or Escape.
- The bottom of the sidebar has a place for the account. It is empty: there is no sign-in on this branch (see SignIn).
