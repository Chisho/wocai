# AgentNode

The agent on the canvas: one compound node that owns its stages and its output files. It is the one bold element of the design.

## Anatomy
- Head: a 28 px icon tile (`surface-3`, the `bot` icon in `type-agent`), the agent name in `title` (15 px, 600), the agent's Copilot model under it in `secondary`, `text-secondary` ("default model" when the agent names none); a menu button.
- One 28 px row per stage: the state circle (StateIndicators), the stage number (10, 20, 30) in tabular figures, the stage name, and the state label on the right. Row actions (open rules, open in VS Code) replace the label on hover.
- A numbered stage folder with no node has a row in stage order too: the folder name, the text "Not on canvas", "Add to canvas" and delete. It has no Run, reorder or VS Code action, and it shows no stage outputs. It shows "running" when a run executes it.
- "no stages yet" shows only when the agent has no row of either kind. An `agent.json` that does not read and a workflow that no run can start show in one error block, each with its heading.
- Output capsules (Capsule) under the stages. An output that no run made yet is a dashed placeholder capsule.
- Foot: the last run's time on the left; Run, Resume or Stop on the right. There is no cost: Copilot reports none.

## States
- Idle: every circle is a thin ring. Running: done stages filled, the running stage with the accent ring and pulse, label "Running" in `accent-text`. Finished: all filled checks. Failed: the node border and a 1 px outer ring in `status-danger`, plus one line with the reason. Missing file: a dashed `hairline-strong` border on `surface-1`, the label "File missing" and what to do. Selected: border and 1 px outer ring in `accent-ring`.

## Do not
- Do not fill the node or the tile with `type-agent`; type colors are for icons and small marks.
