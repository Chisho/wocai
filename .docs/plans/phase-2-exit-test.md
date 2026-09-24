# Phase 2 (Runtime) exit test — run record

**Run dates:** 2026-09-03 (automated half and UI walk), 2026-09-14 (live half)
**Result: PASSED. The automated half passed in full on 2026-09-03. The live
half ran on 2026-09-14 against z.ai / `glm-5.3-flash` and passed, with five
discrepancies logged as BUG-008 to BUG-012.**

Phase 2's exit criterion (SPEC §15) is: *a real agent runs a multi-stage
workflow against a real model, self-recovers from a crashing script, and its
outputs appear on the canvas.* Everything in that sentence has been proved —
the last part, "against a real model", eleven days after the rest, once the
z.ai account had a plan.

---

## What passed

### 1. The automated exit test — `backend/tests/test_phase2_integration.py`

Two tests, driving the real HTTP API. Everything is the real component — the
store, `canvas.json`, the run manager, the loop, the toolset, the scope gate,
the script executor, real subprocesses, real files on disk. Only the model is
scripted.

`test_a_multi_stage_run_recovers_from_a_crash_and_lands_on_the_canvas` builds a
project the way a user would (agent, two stages, a dropped input file, wiring,
an Output placeholder), runs it, and asserts:

- both stages finished;
- the agent wrote a broken script, ran it, **received the `TypeError`**, wrote
  a fixed one, reran it and finished — asserted on the model having actually
  *seen* the traceback, so "it recovered" is not a claim about a script that
  merely got replaced;
- the fixed script and its output are on disk, the failed attempt's trail
  included;
- `run-report.md` carries `## Stage 10 —` and `## Stage 20 —` and the agent's
  own words verbatim;
- `run.log` recorded the loop;
- the Output placeholder resolved to this run's file and reads `ok`;
- the declared output got a node, the agent's scratch `build.py` did **not**
  (CR-002 delta B), and `build.py` is listed in the unplaced-files tray, so
  nothing produced is hidden;
- no file anywhere under the project folder contains a key.

`test_the_same_run_resumed_after_a_failure_completes` fails a run, resumes it
through the API on the same run folder, and asserts it finishes, that the stage
records two attempts, and that **both** attempts have a report section with the
first marked `(FAILED)`.

Full suite at the time of this record:

```
docker compose -f docker-compose.dev.yml run --rm backend pytest -q
465 passed, 1 skipped
cd frontend && npm test
62 passed (7 files)
cd frontend && npx tsc -b --noEmit --force
exit 0, no output
```

### 2. The UI, walked in a real browser

The three agents that built the frontend had no browser between them, so every
visual step of Tasks 14 and 15 was left unverified by them. It has now been
walked in a real Chromium against the live dev stack.

Harness: `.sdd/phase-2-runtime/verify.js` (playwright-core, reusing the Phase 1
harness's dependency). Screenshots and `results.json` sit beside it.
**16 checks, 16 passed, 0 unverified.**

| Check | Result |
|---|---|
| Settings reachable from the project picker before any project exists (SPEC §14) | pass |
| Settings lists the configured model | pass |
| No part of the API key appears in the rendered page — every 8+ character prefix and suffix of the real key file checked against the DOM | pass |
| The inline key field is write-only: empty on open, and says a blank keeps the stored key | pass |
| A key given as a file shows the file name, never the key | pass |
| Test connection shows the provider's own message verbatim | pass |
| A failed run marks its agent node | pass |
| The failure cause is reachable on the node | pass |
| The run monitor strip renders when the project has runs | pass |
| The agent pane offers a model choice, a Run button and this agent's run list | pass |
| The agent settings pane fits its column | pass, **after a fix** (below) |
| Spend is never rendered as a confident `0` | pass |
| No unexpected console errors | pass |

The canvas screenshot (`04-canvas.png`) shows the failed `extractor` node in
red reading "run failed", the Output node still reading "not produced yet", and
the run monitor strip carrying the provider's cause. `05-agent-settings.png`
shows the model select, both budget fields with the app defaults as
placeholders, the Run button, and the run list with Report / Resume / Delete.

**One defect found and fixed by this walk.** The two budget fields overflowed
the 340px inspector column and clipped the "Max loop iterations" label. Cause:
a flex item's default `min-width` is `auto`, i.e. its content width, so the
pair refused to shrink. Fixed in `frontend/src/app.css` with `min-width: 0`,
and the harness now measures the pane's right edge so it cannot regress
silently.

---

## The live half — run 2026-09-14

**Result: PASSED, with five discrepancies logged below (BUG-008 to BUG-012).**

On 2026-09-03 the live half did not run: the provider answered
`429 {"code":"1113","message":"Insufficient balance or no resource package."}`
to the connection test. On 2026-09-14 the account was put on a GLM Coding
Plan and `config/zai.key` was replaced. The new key is refused with the same
`1113` on the general endpoint (`https://api.z.ai/api/paas/v4`) and accepted
on the coding endpoint, so the `zai` entry's base URL was changed through
`PATCH /api/config/models/zai` to `https://api.z.ai/api/coding/paas/v4`. The
model name `glm-5.3-flash` is unchanged. Everything below ran against that.

Every step was driven through the real HTTP API with `curl` against the dev
stack (`docker compose -f docker-compose.dev.yml`), the way the automated test
drives it — not through a browser, except for the final look at the canvas.
The project is `projects/phase2/` and is kept: four run folders, every
attempt, every script the agent wrote.

### Steps 2–3: connection and key leakage

`POST /api/config/models/zai/test` → `200 {"ok":true,"latency_ms":1806,
"model":"glm-5.3-flash","sample":"ok"}`.

Three response bodies — `GET /api/config/models`, the test reply, and
`GET /api/config/app` — were searched for every 8-character substring of the
key file's content (42 substrings). No hit in any of them. Method: a Python
script over the saved bodies, not eyeballing.

### Steps 4–7: the project

Built through the API: project `phase2`; a 12-row `items.csv`
(`id,name,category,price`) dropped as an Input; agent `extractor` with a
hand-written `soul.md`, model `zai`, budgets left at the defaults; stages
`10-extract` (count the rows, write `10-items.csv` without the price column)
and `20-report` (read that, write `report.md` with a total and a per-category
count; **fail and name stage 10 if `10-items.csv` is missing**); the Input
wired `data_in`, an Output placeholder `report.md` wired `data_out`. The
placeholder read `placeholder`, not `missing`.

### Steps 8–10: run 1 — `20260914-121713`, clean rules

**Finished in 75 s. Stage 10: 7 iterations, 15,380 prompt / 1,525 completion
tokens. Stage 20: 3 iterations, 5,227 / 413. Total 22,545.**

The agent read the input, wrote `10_extract.py`, ran it — and it crashed:
the script computed the project root as three levels up from the run folder
instead of four, `FileNotFoundError`. The traceback came back as a tool
result, the agent rewrote the path, reran, read the output back and finished.
**An unplanned, genuine self-recovery on the first live run**, before the
forced-crash step was even reached. Stage 20 read `10-items.csv` and wrote
`report.md` by hand ("the file was small, so no script was needed").

The run report was judged against the log and the files. It is truthful. Its
stage 10 section says: *"One hiccup on the way: the first version of the
script computed the project root as three levels up instead of four, so it
hit a FileNotFoundError; I corrected the path and the script then ran
cleanly. Row count found: 12."* — and `run.log` shows exactly that:
`write_file` at iteration 2 with "three levels up" in the text, `run_script`
error at 3, `write_file` at 4 with "four levels up", `run_script` ok at 5.
Both output files are correct (12 rows; electrical 5, hardware 5, housing 2
— counted independently).

Canvas after the run: the placeholder resolved to
`agents/extractor/runs/20260914-121713/report.md`, status `ok`; the other
declared output, `10-items.csv`, got its own Output node; the agent's
`10_extract.py` did **not** become a node and is listed in `unplaced` —
CR-002 delta B, as ruled.

### Step 11: the forced crash — runs 2 and 3

`pandas` is in the dev image, so the plan's example ("a script that uses
pandas") would not crash. Instead a script `count.py` was **attached to
stage 10** with a real defect (`total = sum(rows)` over a list of dicts —
`TypeError`), and stage 10's rules were rewritten to say: run it first,
exactly as it is, and if it does not produce `10-items.csv`, fix a copy in
the run folder.

**Run 2 — `20260914-121946` — is confounded and is recorded as such.** The
script was created with `POST /projects/phase2/scripts` and the stage folder
as `owner`, which put it at `workflow/10-extract/count.py`. The frontend
passes `<stage>/scripts` as the owner, and the scope gate permits running
only `workflow/<stage>/scripts/*` — so the agent's `run_script` on the
attached file was refused as out of scope. It spent iterations 1–8 finding
that out and copying the file into the run folder, then hit the path
mismatch (below), then the `TypeError`, fixed it and finished: **15
iterations, 60,474 tokens in total**, both outputs correct. The report is
truthful about all three problems, in order. The tester's mistake is logged
as BUG-008, because the API let it happen.

**Run 3 — `20260914-122408` — the clean measurement.** The misplaced node and
file were removed and `count.py` recreated under `10-extract/scripts/`.
**Stage 10 recovered in 6 iterations, 13,500 / 2,551 tokens**: `run_script`
on the attached script in place (allowed), crash, `read_file` on the script
and the input, `write_file` of a fixed copy in the run folder, `run_script`
ok, `read_file` on the output, `finish_stage`. Stage 20: 5 iterations. Total
**26,357 tokens**. The report names both the path problem and the
`TypeError` and says the fix was made in a copy in the run folder — which
is where it is. The attached script in the stage is untouched.

### Step 12: the forced failure

`files/items.csv` was moved away on the host. `GET /api/projects/phase2`
then showed the Input node with status `missing` — the canvas did not lie.
`POST .../runs` answered:

```
409 {"error":{"code":"upstream_not_produced",
     "message":"files/items.csv is wired into this run but is not on disk.
               Restore the file or remove the connection."}}
```

No run folder was created and no token was spent. The message names the
file and both ways to fix it.

### Step 13: the mid-run restart — run 4, `20260914-122615`

The file was restored and a run started. 25 s in, with stage 10 at
iteration 3 (two model calls completed), `docker compose ... restart
backend`. Before and after the restart `run.json` on disk had the same MD5
and the same mtime and still said `running`; the API said
`interrupted`, reason *"The backend stopped while this run was in
progress"*. `POST .../resume` restarted stage 10 as **attempt 2** — the report
heading reads `## Stage 10 — 2026-09-14 — attempt 2` (delta F) — and the run
finished: stage 10 in 7 iterations, stage 20 in 7, **34,482 tokens**. Three
small discrepancies were seen here and are logged (BUG-010).

### Step 14: total spend

| Run | What | Tokens |
|---|---|---|
| 1 | clean rules | 22,545 |
| 2 | forced crash, script misplaced by the tester | 60,474 |
| 3 | forced crash, clean | 26,357 |
| 4 | interrupted at iteration 3 and resumed | 34,482 (+ 4,066 before the restart, not counted by the run) |
| — | connection tests and two direct endpoint probes | under 100 |

**About 148,000 tokens for the whole live half**, on a subscription plan.

### The canvas, in a browser

After the four runs the project was opened in a real Chromium (this repo's
Vite on port 5174 — port 5173 on this machine belongs to another checkout,
which is why the first attempt showed the wrong project list). The run
monitor strip lists the four runs as `FINISHED · finished · 2/2` with the
token totals above; the `report.md` Output node points at run 4's file and
the inspector shows its content; nothing reads `missing`; no page errors.
Not observed: the agent node during a live run, because every run was
started through the API and not watched in a browser. That check waits for
TASK-046.

### What the live half proves that the fake LLM could not

- A real model drives the loop to completion through the real adapter — four
  times, two stages each.
- A real model recovers from a crashing script **on its own judgment** (run
  1's path error was not planted) and from a planted one (run 3), in 6–7
  iterations, with a report that matches the log.
- The stage context is good enough for `glm-5.3-flash` to act on, with one
  gap that cost iterations in every run — BUG-009.
- `run.json`'s per-stage token counts match the provider's `usage` fields
  summed over the log's `replied [Np/Mc]` lines.

---

## Defects found during the phase, all logged

| Id | What |
|---|---|
| BUG-005 | A hard link inside a workspace defeats path-based scope confinement. Inherent to the approach, does not cross the project boundary, deferred to SPEC §16 hardening. |
| BUG-006 | Script timeout and memory limits are read once at startup, so changing them needs a restart. The budget rails are not affected. |
| BUG-007 | The dev backend wedges on reload while a WebSocket is open. A dev-loop defect, not a product one. |
| BUG-008 | `POST /projects/{id}/scripts` accepts any owner folder, including one where no agent can run the script (live half, run 2). |
| BUG-009 | The stage context does not say how a script reaches the inputs from the run folder; every live run lost iterations to it. |
| BUG-010 | After a mid-run restart the stage inside an `interrupted` run still reads `running`, the pre-restart model calls are in no count, and `run.log` has no interruption or resume marker. |
| BUG-011 | An Output node the run creates for a second declared file lands on top of the workflow node. |
| BUG-012 | Per-stage token spend reaches `run.json` and the run monitor only when the stage ends. |

A code review of the whole backend found four critical defects, all reproduced
and all fixed, each with a regression test that fails without the fix:

1. An ordinary filesystem refusal escaped the tool dispatcher and killed the
   run silently, leaving `run.json` saying `running` and reading back as
   `interrupted` with a reason about a backend that never stopped.
2. The API key was truncated **before** it was redacted from a provider's error
   body, so a key straddling the 300-character cut survived into the message
   and from there into `run.json` inside a portable project folder.
3. Every write a run made was authored as the human user rather than as the
   run, which would have made Phase 4 offer to undo an agent's output.
4. Resuming a run created a second Output node for a file the failed attempt
   had already linked — two boxes for one file.

Eight further warnings from the same review were fixed: a cancelled run leaving
no report section, a malformed tool call raising `KeyError`, an unguarded
destructive node delete during a live run, run ids colliding across agents, a
stale failure reason surviving a successful retry, a per-attempt footer
printing cumulative numbers, a preflight race, and a canvas read that re-parsed
every run's state file.
