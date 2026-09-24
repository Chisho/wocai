# Phase 6 — exit-test record

Run 2026-09-24 (TASK-060a) on this Windows 11 machine with Docker Desktop.
The user's own production container (`wocai_opus_5_0-wocai-1`, port 8700)
was left running throughout and untouched; every check below used the dev
container, a separately-built `wocai:latest` image, or the e2e harness's own
temporary root and ports (8701/8702/5174) — never port 8700, never the
repository's `config/` or `projects/`.

## What this exit test proves

SPEC §15 item 6: "an input dropped, an agent created with an output declared
in its template, wired and run under the mock model shows one agent node
whose docked output resolves and opens in a file window; the Assistant's
replies survive a reload." Both halves are now covered by
`frontend/e2e/happy-path.spec.ts`, run against `backend/tests/e2e_backend.py`
(a temporary root, the scripted OpenAI-compatible mock, no real token spent —
the only key string anywhere in this world is `e2e-not-a-key`).

## Suites

- Backend: `docker compose -f docker-compose.dev.yml run --rm backend
  pytest -q` → **872 passed, 1 skipped** in 51.24 s.
- Frontend: `cd frontend && npm test` → **411 passed, 38 files** in 20.72 s;
  `npx tsc -b --noEmit` → clean, no output; `npm run lint` → exit 0, 0
  errors, 7 pre-existing warnings (`react(set-state-in-effect)` in
  `FileEditor.tsx`, `MemoryDrawer.tsx` ×2, `FileWindow.tsx` ×2,
  `TurnItem.tsx`, `AgentSettings.tsx`) — none in a file this task touched,
  and no change was made to silence them (out of scope: this task edits only
  the e2e spec and this record).
- E2E: `cd frontend && npm run e2e` → **2 passed** in 9.1 s (the runner's own
  `docker rm -f wocai-e2e` ran clean before and after; no lingering container
  afterwards).
- Production image build: `docker compose build` → succeeded,
  `Image wocai:latest Built`. Build only — **not** brought `up`, per this
  task's constraint that port 8700 may already be in use by the user's own
  container (it was: `wocai_opus_5_0-wocai-1` stayed up and reachable the
  whole time). The only notice was Vite's routine "chunk larger than 500 kB"
  warning on `index-*.js` (1.7 MB / 518 kB gzipped) — a build-time notice,
  not a failure, and unrelated to this task's changes.

## Changes made (this task's whole diff)

- `frontend/e2e/happy-path.spec.ts` — extended the existing Phase 5 happy
  path to the Phase 6 shape and added a second test:
  - The file header comment was rewritten to describe the D1/D2/D3/D8 flow
    and to explain why the second test's plain Assistant reply needs no
    change to the mock (see below).
  - After declaring the `report.md` output through the inspector's
    `OutputsEditor` (`output-add` / `output-name-0` / `output-save` — the
    same testids the pre-existing test already used; **not** created via the
    API, matching D2's "an Output is never created from the canvas"), the
    test now asserts, **before** the run: exactly one `[data-node-type=agent]`
    node, and the docked `[data-node-type=output]` row showing `report.md`
    with the `wocai-node-placeholder` class and the "not produced yet" hint —
    proving the placeholder state SPEC calls out ("Placeholder Outputs are
    legitimate: an Output node can exist before any run").
  - After the run finishes (the pre-existing "no longer a placeholder" and
    run-monitor/run-record assertions, unchanged), the test now
    double-clicks the resolved Output row (`AgentNode.tsx`'s `OutputRow`
    `onDoubleClick`, which opens `output.resolved_path` in a file window),
    asserts the floating window (found by `[data-testid^="file-window-"]`,
    since `WindowLayer` portals it onto `document.body`, outside the canvas
    panel) shows the path and the produced text ("Done." — the literal
    content the mock's `write_file` call wrote), then closes it via its
    "Close" button and asserts it is gone.
  - A second test, `"the Assistant's replies survive a reload"`: sends "Say
    hi" through the Composer against the mock's plain-reply fallback ("Hello
    from the e2e mock." — `agent_policy`'s branch for any system prompt that
    does not contain the runtime's "run folder for this run is" text, which
    an Assistant turn's system prompt never does), asserts one `.turn-reply`
    with that text, reloads the page (no client-side "current project"
    persistence exists — `App.tsx` keeps `projectId` in React state only, so
    a reload always lands back on the picker), reopens the same project by
    name, and asserts the same single reply is still there — read back
    through `GET /assistant/turns` via the socket's own resync-on-open
    (`api/ws.ts`), not anything buffered client-side.
- No change was needed in `backend/tests/e2e_backend.py`: its existing
  `agent_policy` function already answers any non-stage system prompt with
  `ok_text("Hello from the e2e mock.")`, and the Assistant's turn loop runs
  with `text_ends_loop=True` (`wocai/assistant/service.py`), so a plain,
  tool-less reply ends the turn in one call — exactly what the second test
  needed. This was verified by reading `wocai/runtime/loop.py`'s
  `text_ends_loop` branch and `wocai/assistant/service.py`'s `_drive`/
  `observe`, not assumed.
- No other file changed. No application code, no docs file, no `todo.md`
  entry (out of this task's scope by the controller's own dispatch).

## SPEC §15 item 6, mapped to the e2e steps

| Spec clause | e2e step |
|---|---|
| "an input dropped" | `dropFileOnCanvas`: a synthetic OS file `DataTransfer` (no in-page source exists to drag a real host file from) dropped onto the canvas; asserts `[data-node-type=input]` contains `data.csv` |
| "an agent created" | `dragPaletteItemToCanvas` (fix round 1, see below): a real `dragstart` on the palette panel's own `[data-testid=palette-agent]` element (letting `Palette.tsx`'s own handler write the `DataTransfer`), then `dragenter`/`dragover`/`drop` on the React Flow pane inside the *separate* canvas dockview panel, sharing that one `DataTransfer` handle throughout — the same technique is reused for the Stage drag in step 4, dropped onto the agent node |
| "with an output declared in its template" | the inspector's `OutputsEditor`: `output-add` → `output-name-0` → `output-save`, **not** an API call |
| "wired" | a real handle-to-handle mouse drag, input → agent (`data_in`); asserts one `.react-flow__edge` |
| "and run under the mock model" | `agent-model-select` → `e2e-fake`; `run-button`; the run record's `model.label` asserted to be `e2e-fake` via `GET /runs` |
| "shows one agent node" | `toHaveCount(1)` on `[data-node-type=agent]` |
| "whose docked output resolves" | the Output row loses `wocai-node-placeholder` after the run, within 30 s |
| "and opens in a file window" | double-click → `[data-testid^="file-window-"]` shows the path and the produced text; then closed |
| "the Assistant's replies survive a reload" | the second test, in full |

## Fix round 1 (same day, TASK-060a)

The review found the first pass had not delivered the brief's explicit "one
drag from the palette through dockview": both the agent drag (then line 89)
and the Stage-onto-agent drag (then line 105) used the pre-existing
`dropOnCanvas` helper, which builds its own `DataTransfer` in
`page.evaluateHandle` and dispatches a bare `drop` straight onto
`[data-testid=canvas]` — never touching a real `Palette.tsx` DOM node, and
never crossing dockview's own panel markup at all (`[data-testid=canvas]`
*is* the target of Canvas's own listener, so a dispatch straight onto it
proves nothing about anything in between).

Fixed by replacing both of those calls with a new `dragPaletteItemToCanvas`
helper: `dragstart` fires on the real `[data-testid=palette-agent]` /
`[data-testid=palette-stage]` `<li>` inside the **palette** panel — so
`Palette.tsx`'s own `onDragStart` is what writes `application/wocai-object`
and the kind marker into the `DataTransfer`, not the test — and
`dragenter`/`dragover`/`drop` then fire on `.react-flow__pane`, a descendant
of `[data-testid=canvas]` inside the **canvas** panel, a different dockview
panel from the palette's own (`shell/Layout.tsx`'s `components` map keeps
`palette` and `[canvas]` as separate registered panels in separate dockview
groups). All four events share one `DataTransfer` `JSHandle`. This is a real
DOM event traveling from one dockview panel's subtree to another's — the
thing the brief asked to prove — not an OS-level native drag: Chromium
headless has no reliable way to drive one through Playwright's mouse API, so
the drag is still constructed by hand rather than by an actual OS drag
gesture. The Stage drag onto the agent node (step 4) was converted the same
way, on the same reasoning, even though the review's fix instruction named
only the agent creation explicitly — the identical defect class (a palette
drag bypassing the real DOM and dockview) was present there too, in the same
file, and leaving it on the old helper would have left the same gap
half-fixed.

**Result: no defect.** Both drags reached `Canvas.tsx`'s `onDrop` and created
their nodes correctly on the very first run, with no change to any
application file. `npm run e2e` was run twice after the fix — **2 passed**
both times (9.0 s, then 7.9 s) — to check the new drag path is not flaky.
`npx tsc -b --noEmit` stayed clean.

What this still does **not** prove, honestly: a genuine OS-initiated native
HTML5 drag session applies a "protected" drag-data-store mode that makes
`DataTransfer.getData()` return the value only during the `drop` handler (not
during `dragenter`/`dragover`), enforced by the browser's own drag-tracking
state machine — a restriction that exists only for a real native drag, not
for a `DataTransfer` object driven by hand-dispatched events the way this
test (both before and after this fix) does. That gap is unchanged by this
fix and was already true of the original Phase 5/6 test; it is called out
here rather than left implicit. It is not something Playwright's mouse API
can close in Chromium headless, and it is not a product defect — `Canvas.tsx`
only ever calls `getData` inside its own `onDrop`, which is the one phase
real DnD *does* allow it, so the restriction this test cannot exercise would
never have mattered to the real feature working correctly.

## Manual checks not done by automation (to do by hand)

- The `vscode://file/...` deep link actually opening after the inline
  host-path dialog's async `PUT /config/app` save — this depends on the
  browser's user-activation window surviving that await, which Playwright
  cannot meaningfully assert (there is no OS-level "did VS Code launch"
  signal); `frontend/src/vscode/OpenInVsCode.test.tsx` covers the
  component's own logic.
- A live smoke test against a real configured model — manual and explicit
  only, per the rules; not run in this task.
- A visual check of a running agent (the glow ring, animated chain/data_in
  edges) — no visual-regression tooling exists in this repo; the mock's
  single-call stages finish too fast for a screenshot to reliably catch the
  running state anyway. `wocai-node-running`'s CSS and the edge styles are
  unit-covered only by `theme.test.ts`/`colorLiterals.test.ts` (token
  presence), not by a rendered screenshot.

## Discrepancies found

None against application code. Every suite passed, including after fix round
1 replaced the palette drags with real DOM-sourced drags crossing dockview's
own panel boundaries (previous section) — the drop reached `Canvas.tsx`'s
handler correctly on the first attempt in both of two runs, so no dockview
overlay defect exists for this path. Nothing in the Phase 6 implementation
needed to be worked around or the test weakened to pass. No BUG is proposed
for Phase 7 out of this task.

One honest limitation remains, not a discrepancy against the product: this
e2e cannot drive a genuine OS-level native HTML5 drag session (Chromium
headless has no reliable way to do so through Playwright's mouse API), so
the browser's native "protected drag data store" `getData()` restriction —
which applies only during a real native drag, confining `getData()` to the
`drop` phase — is never exercised, on the agent/Stage drags either before or
after this fix. See "Fix round 1" above for why this does not put the real
feature at risk (`Canvas.tsx` only ever reads `getData` from its own `onDrop`,
the one phase a real drag does allow it).

## Final whole-phase review and fix wave — 2026-09-24

After the checks above, a final review of the whole phase found three
defects and several smaller items; all were fixed in one wave and re-reviewed
(see TASK-060 in `.docs/todo_done.md`). The pin route is now
`POST /projects/{id}/outputs/pin` with the Output id in the body. Results
after the wave: backend 874 passed, 1 skipped; frontend 425 passed (38 files),
`tsc` clean, lint 7 warnings (all older); `npm run e2e` 2 passed; build OK.
One residual defect is logged as BUG-032 (the Settings overlay leaves the
shell reachable by keyboard). The three checks listed above as "to do by
hand" are still to do; they are carried in TASK-061.
