# Phase 1 (Skeleton) exit test — run record

**Run date:** 2026-09-02
**Executed by:** Task 16 (frontend-developer agent), following
`.sdd/phase-1-skeleton/task-16-brief.md`'s 12-step script verbatim.
**Environment:** `docker compose -f docker-compose.dev.yml up -d --build`
(backend, port 8700) + `cd frontend && npm run dev` (Vite, port 5173), driven
by a real headless Chromium via Playwright.

**Harness:** `.sdd/phase-1-skeleton/task-16-harness/verify.js`, adapted from
the Task 15 harness (`dropOsFiles`, `dropPaletteItem` and its documented
`page.dragAndDrop` limitation, carried over unchanged) and the Task 13/14
harnesses (stage add/reorder/delete, handle-to-handle wiring, inspector
load/edit/save). It also drives the container restart itself
(`docker compose down` / `up -d` via `child_process`) from inside one
continuous browser session, so the WebSocket-drop-and-resync path is
genuinely exercised rather than asserted by hand. Full output of the final
run: `.sdd/phase-1-skeleton/task-16-harness/run.log`. Screenshots:
`step10-after-restart.png`, `step11-rules-md-deleted.png`,
`step11b-missing.png`, `step12-reconciled.png` (same directory).

**Overall result: PASSED WITH ISSUES.** All 12 steps ran to completion
without a crash. Two genuine discrepancies from the brief's expected
behavior were found and are recorded below rather than worked around
silently — per this project's run-report discipline, that is the intended
outcome of an exit test, not a failure of the test itself.

---

## Step-by-step record

### Step 1 — start the stack

```
docker compose -f docker-compose.dev.yml up -d --build
cd frontend && npm run dev
```

Backend built and started cleanly (cached layers; the editable install
survived the bind mount as designed). `curl http://127.0.0.1:8700/api/health`
→ `{"status":"ok"}`. Vite dev server answered `200` at `http://localhost:5173/`.
**Result: as expected.**

### Step 2 — create project "smoke"

Filled `.picker-new input` with `smoke`, clicked `.picker-new button`. Landed
on `.canvas .react-flow__pane`; `projects/smoke/canvas.json` exists.
**Result: as expected.**

### Step 3 — drag two files onto the canvas

Simulated an OS file drop (synthetic `DataTransfer` carrying real `File`
objects, dispatched as dragenter/dragover/drop — real drag-out-of-Explorer
input is not something Playwright can drive; this reaches the identical
`onDrop` code path). Two Input nodes appeared
(`.wocai-node-input` count = 2); `projects/smoke/files/` contains
`input-one.md` and `input-two.txt`.
**Result: as expected.**

### Step 4 — create agent "extractor"; edit and save `soul.md`

Palette-dropped an Agent (`window.prompt` → "extractor"); both the Agent and
its Workflow node rendered. Selected the Agent, the inspector loaded
`soul.md` in the CodeMirror editor. Replaced the content, clicked Save.
`agents/extractor/soul.md` on disk matched exactly what was typed.
**Result: as expected.**

### Step 5 — add stages, insert one between them

Added stages `extract` then `classify` (folders `10-extract`, `20-classify`).
Clicked the `+` insert control between the two rows, named the new stage
`normalize`. Resulting folders: `10-extract`, `15-normalize`, `20-classify`
— exactly matching the brief.
**Result: as expected.**

### Step 6 — reorder to put "classify" first

Two "move up" clicks on the classify row. Folders renumbered to
`10-classify`, `20-extract`, `30-normalize` — exactly matching the brief.
**Result: as expected.**

### Step 7 — create a script in `10-classify/scripts/` and attach it

**Discrepancy found, recorded, not worked around.** The canvas
drag-and-drop UI's Script creation (`Canvas.tsx`'s `onDrop`, `kind ===
'script'` branch) only accepts a drop target whose resolved
`node.type === 'agent'` — a Script can only be created directly under
`agents/<agent>/`. Stage rows are not separate React Flow nodes
(`Canvas.tsx` filters `type !== 'stage'` out of `flowNodes`, and they live
inside the workflow node's own DOM), so there is **no drop target on the
canvas today that lands a new Script inside a stage's own `scripts/`
folder.** The backend places no such restriction — `CreateScript.owner` is
documented as "project-relative folder the script lives in", and the
`POST /api/projects/{id}/scripts` route accepts any folder — only the
canvas UI's hit-testing does.

To still exercise "create a script in `10-classify/scripts/` and attach it
to that stage" as asked, this step called the same mutation API directly
(still the one write path — no direct disk I/O) with `owner` pointed at the
stage's own `scripts/` folder, confirmed the file landed at
`agents/extractor/workflow/10-classify/scripts/classify-rules.py`, then
performed the *attach* wiring itself through the real UI (dragging from the
script's source handle to the stage row's target handle) — which does work
today; the stage row renders a target `Handle` for exactly this edge type.
`canvas.json` recorded one `attach` edge from the script node to the
classify stage node.

**Recommendation:** this is UI-scope gap, not a backend gap — worth a BUG
entry for Phase 2/5 polish (attaching a script to a *specific stage* via
drag-and-drop, not just to the agent as a whole).

### Step 8 — wire Inputs → Agent; create and wire an Output placeholder

Both Input nodes wired to the Agent (`data_in` × 2). Palette-dropped an
Output onto the Agent node, named `report.md`; it rendered with class
`wocai-node-output wocai-node-placeholder` (placeholder, not missing — the
"legitimate pre-run placeholder" state per SPEC §2 was rendered correctly).
Wired Agent → Output (`data_out` × 1). `canvas.json` totals before restart:
**9 nodes, 4 edges.**
**Result: as expected.**

### Step 9 — list `projects/smoke` on the host

```
agents/
  extractor/
    agent.json
    runs/
    soul.md
    workflow/
      10-classify/
        rules.md
        scripts/
          classify-rules.py
      20-extract/
        rules.md
        scripts/
      30-normalize/
        rules.md
        scripts/
    workspace/
canvas.json
files/
  input-one.md
  input-two.txt
history/
```

This matches SPEC §3's contract exactly: the four top-level entries
(`agents/`, `canvas.json`, `files/`, `history/`), one `soul.md` +
`agent.json` + `workflow/` + `workspace/` per agent, one `rules.md` (+
`scripts/`) per numbered stage folder, and `runs/` present but empty (no
runs exist yet — correct for Phase 1, which has no runtime). `history/` is
present and empty, matching the plan's note that it is scaffolded but
written by nobody until Phase 4.
**Result: as expected.**

### Step 10 — restart the container; canvas must reconstruct identically

`docker compose -f docker-compose.dev.yml down` then `up -d`, executed from
inside the still-open browser session's test script. The open page's
WebSocket dropped (`ws://localhost:5173/ws?project=smoke failed: Connection
closed before receiving a handshake response`, logged twice — once for the
drop, once as the backoff reconnect attempt found nothing yet), confirming
the drop was real, not simulated. Waited for `/api/health` to answer again
(back within a few seconds), then reloaded the browser and reselected
"smoke".

Compared `canvas.json`'s full node set (id, type, path, position, parent)
and full edge list, byte-for-byte, from immediately before `down` to
immediately after `up -d` + reload:

- **Node count: 9 before, 9 after. Identical (all fields).**
- **Edges: identical.**
- Rendered node counts after restart+reload:
  `{"input":2,"agent":1,"workflow":1,"script":1,"output":1}` — matches.
- Stage labels after restart+reload: `10-classify, 20-extract, 30-normalize`
  — matches.

**Result: as expected.** This is the plan's central exit criterion and it
held: the server is authoritative, `canvas.json` alone reconstructed the
entire canvas, and the WebSocket reconnect path was genuinely exercised
(not assumed).

### Step 11 — delete `.../10-classify/rules.md`; stage must render "missing"

**Discrepancy found, recorded, not worked around.** Deleted only
`agents/extractor/workflow/10-classify/rules.md` (the exact path the brief
names), leaving the stage folder itself in place (it still contains
`scripts/`). Reloaded and reselected the project — the app **did not
crash** (canvas pane rendered fine), but the classify stage did **not**
render as "missing". Selecting it in the inspector triggered a `GET
/api/projects/smoke/file?path=...rules.md` that came back **404**, and the
inspector showed `.inspector-error` with the text:

> `'agents/extractor/workflow/10-classify/rules.md' is not a file in this
> project`

— not the `.inspector-missing` reconcile panel the brief describes.

**Root cause (read directly from the backend, not guessed):**
`wocai/store/store.py`'s `_status_for` derives a node's status from whether
`(root / node.path).exists()`. For a stage node, `node.path` is the **stage
folder** (`agents/.../workflow/10-classify`), not its `rules.md` — SPEC §2's
object table lists the stage's backing file as
`workflow/<nn>-<name>/rules.md (+ scripts/)`, but the implementation's
canvas registry points stage nodes at the *folder*, and existence is
folder-existence. Deleting only the file inside an otherwise-intact folder
(which still has a live `scripts/` subfolder from Step 7's attached script)
leaves the folder present, so status stays `"ok"` and the file read simply
404s when something tries to open the now-missing `rules.md`.

Every prior harness that exercised this seam (Tasks 13, 14, 15) deleted the
**whole stage folder** with `fs.rmSync(dir, { recursive: true, force: true
})`, not just `rules.md` — so this exact scenario (file gone, folder
intact) was never previously exercised, and this is the first time the
brief's literal script surfaced it.

**App-keeps-working requirement: still met** — no crash, the canvas
remained fully interactive, and the failure mode (a clear, on-screen error
message naming the missing file) is a reasonable one, just not the specific
"missing backing file" reconcile UI the brief expects for this exact
manipulation.

**Supplementary check (Step 11b, added to still exercise the documented
path in this same run):** removed the *entire* `10-classify` folder (the
scenario Tasks 13–15 verified). This time the stage genuinely flipped to
`status: "missing"`; the inspector correctly showed `.inspector-missing`
with the text "The backing file for this node is gone from disk:
agents/extractor/workflow/10-classify" and both reconcile controls (Remove
node / Re-point). App remained fully responsive throughout.

### Step 12 — reconcile; canvas returns to all-ok

Recreated the stage folder, `rules.md`, and the attached script file at
their original paths directly on disk (mirroring "the user restores the
file"), then used the inspector's Re-point control, submitting the stage's
own original path back to itself.

**A second discrepancy surfaced here, also recorded rather than smoothed
over.** Across three harness runs of this exact step:

- Run 1: `PATCH /api/projects/smoke/nodes/<classify>` → **409 Conflict**.
- Run 2: same call → **409 Conflict** again.
- Run 3 (the one whose full log is kept as `run.log`): the call returned
  **200**, immediately followed by a *second*, unprompted `PATCH` to the
  exact same endpoint returning **409** — visible in the browser's own
  network log without any further harness action.

**Root cause (read directly from the backend, reproducible by inspection
regardless of the runtime inconsistency above):**
`_assert_no_node_collision` in `backend/wocai/store/commands.py` refuses a
repoint whenever another node's path is nested under the target path
(`other.path.startswith(path + "/")`) — meant to stop a repoint from turning
an unrelated node's folder into a deletable ancestor. But it does not
exempt a node's *own children*: the classify stage's attached script lives
at `agents/extractor/workflow/10-classify/scripts/classify-rules.py`, which
is nested under the stage's own path — so re-pointing the stage **back to
its own original path** is rejected as a collision with its own child. The
existing test suite's repoint-reconcile coverage
(`test_reconciling_by_repointing_restores_an_ok_status` in
`backend/tests/test_reconcile.py`) does not catch this: its fixture stage
has no attached script, and it repoints to a genuinely different path, not
back to the same one. This is a real gap exposed only by the combination
Step 7 (attach a script to a stage) + Step 12 (repoint that same stage back
to itself) produces — which is exactly what the brief's own script does
when followed end to end.

Because `_status_for` is computed fresh from disk on every read (not cached
from the outcome of the last mutation), restoring the files at their
original path on disk was, on its own, enough to clear the missing status
on the next full resync — independent of whether the repoint call itself
succeeded. After a full page reload (forcing exactly the resync a WebSocket
reconnect would trigger), the canvas showed **0 missing-styled nodes**:
**the canvas did return to all-ok**, but the mechanism was "the file exists
again," not "the repoint mutation succeeded" — and the repoint mutation's
own behavior was flaky across runs (409 / 409 / 200-then-409) in a way that
deserves its own look, separate from the collision logic itself.

**Recommendation:** `_assert_no_node_collision` should exempt a node's own
descendants (paths nested under its *own* current path are not a new
collision — they were already inside its folder before the repoint); a BUG
entry is warranted. The apparent non-determinism across runs (409 vs.
200-then-409 for what should be the same request) should be looked at
independently — it was observed, not explained, and is called out here
rather than assumed away.

---

## Final checkpoint

```
$ docker compose -f docker-compose.dev.yml run --rm backend pytest -v
...
======================== 179 passed, 1 skipped in 2.01s ========================

$ cd frontend && npm test -- --run
 Test Files  4 passed (4)
      Tests  18 passed (18)

$ cd frontend && npx tsc --noEmit
(no output, exit 0)
```

All green, unchanged from the state at the start of Task 16 — this task
wrote no application code, so this checkpoint exists to confirm the exit
test's manual/API activity (creating `projects/smoke`, restarting the
container, deleting and restoring files) left the code and its own test
suite exactly as it found them.

---

## Summary

| # | Step | Result |
|---|---|---|
| 1 | Start the stack | as expected |
| 2 | Create project "smoke" | as expected |
| 3 | Drag two files → Input nodes | as expected |
| 4 | Create agent, edit + save soul.md | as expected |
| 5 | Add stages, insert one between | as expected |
| 6 | Reorder, folders renumber | as expected |
| 7 | Script in stage's scripts/, attach | **discrepancy: UI can't drop a Script onto a stage; done via direct API call** |
| 8 | Wire Inputs→Agent, Output placeholder, Agent→Output | as expected |
| 9 | List `projects/smoke`, matches SPEC §3 | as expected |
| 10 | Restart container, canvas reconstructs identically | as expected (byte-for-byte node/edge match) |
| 11 | Delete stage's `rules.md`, node renders "missing" | **discrepancy: status is folder-existence-based, not file-based — node stayed "ok", inspector 404'd with a clear error instead of the missing-reconcile panel; app did not crash. Supplementary check with the whole folder removed reproduced the documented "missing" behavior correctly.** |
| 12 | Reconcile, canvas returns to all-ok | **discrepancy: repointing a stage that owns an attached script back to its own path is rejected (409, self-collision with its own child) in 2 of 3 runs, with a flaky 200-then-409 in the third; the canvas still reached all-ok because status is disk-existence-based and the files were independently restored, not because the repoint succeeded** |

No application code was changed to produce these results — this document
records the exit test as run, including the two discrepancies, for a
maintainer to triage as BUG entries.
