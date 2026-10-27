# SignIn

**Not built on this branch.** This is the design of Phase 10 of the main line (users), which is deferred there and not in `copilot-local` (SPEC §16). The lists under "After sign-in" name parts of the main line (models, keys, masking) that this branch does not have.

A simple sign-in with an email and a one-time code. Only emails on an allow list get in. The first screen of the app when nobody is signed in.

## Flow
1. **Email**: "Wocai", one line ("Sign in with your email. We send you a code."), the email field and Continue.
2. The app checks the email against the allow list.
   - **On the list (2a)**: "Check your email". The line says that the user has access and names the email. One code field (monospace, centered, wide letter spacing), and Sign in.
   - **Not on the list (2b)**: "No access for this email", the email, and what to do: ask the person who runs this Wocai to add it. One button: "Use a different email".
3. **Wrong code**: the field gets `aria-invalid` and one line under it in `status-danger`: "This code is not correct. Check the email and try again."
- Under the code: "Use a different email" and "Send again", which waits 60 s ("Send again in 0:42").

## The placeholder code
- Until email sending exists, the code is always `DEMO`. A note on the code step says so: "Email is not set up yet. Use the code DEMO." (`surface-3`, a `status-warning` icon).
- When real codes exist, the note goes away; nothing else changes.

## After sign-in
- Each user has a separate projects folder. The user sees, opens, imports from and pins only their own projects; there is no access between users.
- Belong to the user: appearance, pins, the panel layout, the Assistant's model and the Assistant's app-wide memory.
- Shared by all users: the models and their keys, the run defaults and the masking settings.
- The account button (see AccountMenu) shows who is signed in and has Sign out.

## Look
- A centered 360 px card on `surface-0`: `surface-2`, `hairline`, `radius-panel`, 24 px padding. Controls are `lg` and full width.
- A 36 px round icon on `surface-3` on steps 2 and 3: `mail-check` in `accent-text`, or `lock` in `status-danger`.
- Focus goes to the email field, then to the code field. Enter submits each step.
