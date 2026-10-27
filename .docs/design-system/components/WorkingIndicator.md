# WorkingIndicator

A small spark that wiggles while the Assistant thinks or works, so the user always sees that a turn is alive. It is the Assistant's one piece of motion.

## Anatomy
- The spark: 16 px, six rounded rays in `accent-text`. The whole spark wiggles (a small rotation and scale, `duration-wiggle`), and every second ray grows and shrinks at twice that pace.
- Next to it, one line that says what happens now, in `body`: "Thinking…" while Copilot thinks, "Calling `<tool>`…" while one of its tools runs (the tool name that Copilot gives). The words come from the current step of the turn, never from a random list.
- On the right, in `caption` and `text-tertiary`: the elapsed time and "Esc to stop" ("18 s · Esc to stop"). Copilot reports no token count.

## Behavior
1. **Waiting**: after Send, the spark and "Thinking…" show at the end of the conversation at once, and again while Copilot thinks between two tool calls.
2. **Working**: during a tool call, the line names the tool.
3. **Done**: the spark stops and turns `text-tertiary`. One line remains: the time of the turn, with Copy and "Undo this turn" ("Undone" after it).
- When the turn fails or the user stops it, the spark goes away and the line says so in `status-danger` or `text-secondary` ("Failed after 12 s: <reason>", "Stopped after 12 s", "Interrupted after 12 s: the backend stopped").

## Rules
- Motion: the spark is the second exception to "motion only as a response to a user action", next to the running-stage pulse. With reduce motion, the spark does not move; the line still changes.
- `role="status"` with `aria-live="polite"`: screen readers hear the verb when it changes, not the timer.
- The spark is Wocai's own shape. Do not copy another product's mark.
