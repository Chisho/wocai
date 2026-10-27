# FirstRunSetup

The Copilot check page ("Set up Wocai"), shown only when the first check does not find Copilot CLI: two numbered steps on one screen, because they are a real sequence. Step 1, "Install Copilot CLI": the message of the check, the two install commands (`winget install GitHub.Copilot`, `npm install -g @github/copilot`), the sign-in hint, "Check again" and a link to Settings > Copilot. Step 2, "Create your first project". When the first check finds Copilot, the project picker opens at once and this page never shows.

## Use
- Each step is a `surface-2` card with `radius-node`. The number is in a 22 px circle: `text-tertiary` ring (later), `accent-ring` (current), filled `status-success` with a check (done).
- Only the current step shows its controls. A done step shows a one-line summary. A later step is plain text with no card fill.
- "Skip setup" is a plain button at the end; it goes to the project picker.
