# WorkingIndicator

A small spark that wiggles while the Assistant thinks or works, so the user always sees that a turn is alive. It is the Assistant's one piece of motion.

## Anatomy
- The spark: 16 px, six rounded rays in `accent-text`. The whole spark wiggles (a small rotation and scale, `duration-wiggle`), and every second ray grows and shrinks at twice that pace.
- Next to it, one line that says what happens now, in `body`: "Thinking…", "Reading `stderr.txt`…", "Running `check_totals.py`…". The verb comes from the current step of the turn, never from a random list.
- On the right, in `caption` and `text-tertiary`: the elapsed time and, once the first model call has ended, the token count ("18 s · 2.1k tokens"). The count changes after each model call. Before that it says "Esc to stop".

## Behavior
1. **Waiting**: after Send, the spark and "Thinking…" show at the end of the conversation at once, and again while the model thinks between two tool calls.
2. **Working**: during a tool call, the line names the tool and its main argument. The tool row above shows "Running…".
3. **Done**: the spark stops and turns `text-tertiary`. One line remains: the time, the tokens, the cache hit rate and the cost of the turn, with Copy and "Undo this turn".
- When the turn fails or the user stops it, the spark goes away and the line says so in `status-danger` or `text-secondary` ("Stopped after 12 s").

## Rules
- Motion: the spark is the second exception to "motion only as a response to a user action", next to the running-stage pulse. With reduce motion, the spark does not move; the line still changes.
- `role="status"` with `aria-live="polite"`: screen readers hear the verb when it changes, not the timer.
- The spark is Wocai's own shape. Do not copy another product's mark.
