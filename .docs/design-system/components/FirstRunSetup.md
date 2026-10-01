# FirstRunSetup

The setup screen when no model exists: three numbered steps on one screen, because they are a real sequence.

## Use
- Each step is a `surface-2` card with `radius-node`. The number is in a 22 px circle: `text-tertiary` ring (later), `accent-ring` (current), filled `status-success` with a check (done).
- Only the current step shows its controls. A done step shows a one-line summary. A later step is plain text with no card fill.
- "Skip setup" is a plain button at the end; it goes to the project picker.
