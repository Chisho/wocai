# Console

The live log of a run, in the lower right of the default layout: the `[stage]` lines of each attempt, Copilot's messages and tool calls, script output and errors, as they happen. It reads the run's `run.log`, `stdout.txt` and `stderr.txt`; it shows files that exist, and never adds state.

## Anatomy
- The panel shares its group with Runs and History; Console is the first tab.
- Bar: a state dot and the run select (the running run by default, else the last one), the "All / Errors" filter, Follow (keeps the view at the end; on while the user is at the end), and "Open run.log" in a file window.
- Lines: `code-small`, a time column 9ch wide (it holds `HH:MM:SS` at every text size; it does not wrap) in `text-tertiary` with tabular figures, then the message.
  - Stage heading: `text-primary`, 600, with space above.
  - A message of Copilot: `text-primary`.
  - Tool call: "›", the tool name that Copilot gives and its arguments, in `text-secondary`.
  - Tool output and script output: `text-secondary`.
  - A raw line (a Copilot line that Wocai cannot read as an event): `text-tertiary`.
  - Error and traceback: `status-danger` on a `surface-3` band, kept whole.
  - Success: "✓" and the result in `status-success`.
  - The live line ends with a block cursor in `accent-ring` (no blink with reduce motion).

## Rules
- A crashing script is a result for Copilot, not a run failure: the console shows the traceback, and the next line shows what Copilot did about it.
- A `[stage] … ended: <ended_by>` line is an error line unless the stage ended with `finish_stage`.
- Do not tint the whole console. Do not use a dark terminal background in the light theme; the console follows the theme.
