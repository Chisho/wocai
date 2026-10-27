# AccountMenu

**Not built on this branch** (Phase 10 of the main line, see SignIn).

Shows who is signed in, and signs out. The user's initial in a small circle, in the top right of the project picker, next to Settings.

## Anatomy
- The button: a 20 px circle on `surface-4` with the first letter of the email in `caption` 600. Tooltip and `aria-label`: the email.
- The menu: the initial at 32 px, the email (600) and one line in `text-secondary` ("Signed in · 7 projects"), a separator, then "Sign out".

## Rules
- Sign out goes back to SignIn. Open file windows with unsaved changes ask first, as when a project closes.
- The menu shows only the signed-in user. There is no list of other users and no switch between users.
- In a project, the toolbar has no account button. Settings shows the user and Sign out at the bottom of its sidebar (see SettingsSheet).
