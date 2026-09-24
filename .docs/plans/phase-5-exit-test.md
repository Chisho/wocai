# Phase 5 (Polish & hardening) — exit-test record

Run 2026-09-18 by the controller, on this Windows 11 machine with Docker
Desktop, against the production image built from the final tree
(`docker compose build`, image `wocai:latest`). Every check below was run
after the final fix wave; the two live checks spent a few thousand tokens
against z.ai / `glm-5.3-flash` on the coding endpoint, manually and
explicitly. No automated test spends a token.

## What the phase proves

- One image, one process: `docker compose up` serves the API and the built
  UI at `http://localhost:8700`; the container runs as uid 1000 with `init`,
  `no-new-privileges` and every capability dropped; `/app/static` is
  root-owned; the healthcheck reports healthy.
- The first-run flow of SPEC §14 works end to end through the real UI.
- A run's spend is live, its rails are recorded, and a hard stop names the
  rail and both numbers.
- An edit made on the host is recorded through the production image's
  polling watcher and undone.
- The browser happy path passes against a scripted model on a temporary
  root.
- `docker compose down` and the dev reload finish with a WebSocket attached
  (BUG-007).

## Suites (the container is the source of truth)

- Backend: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
  → **767 passed, 1 skipped** (the 8.3-alias path test the container
  filesystem cannot produce). Was 666 / 1 after Phase 4.
- Frontend: `npm test` → **122 passed, 15 files**; `npx tsc -b --noEmit`
  clean; `npm run lint` 0 errors (5 pre-existing warnings, none in files the
  phase wrote). Was 90 after Phase 4.
- Browser: `npm run e2e` → **1 passed** (6.3 s; the test body 1.5 s), 8/8
  green runs during Task 7, 5/5 during the fix wave, 1/1 on the final tree.

## The checks

### 1. Production image, first run — passed

From a clean `config/` (the real `app.json` and `models.json` parked in a
folder outside the mounted config, the key file `zai.key` left in place and
never read) and the existing `projects/`:

1. `docker compose up -d`; `GET /api/health` → `{"status":"ok"}`; `GET /` →
   `200 text/html`; `docker compose logs` → `file watcher: polling every
   2000 ms`; `GET /api/nope` → 404 and `GET /ws` → 404 (not `index.html`).
2. The setup screen shows. Step 1: a model `zai` on
   `https://api.z.ai/api/coding/paas/v4`, `glm-5.3-flash`, with the key as
   a **file** (`zai.key`) — never pasted. Step 2: Test connection → `ok —
   2362 ms · glm-5.3-flash · replied "ok"` (one live completion). Step 3:
   the Assistant model and the host projects path saved in one PUT; the
   setup stays on screen (BUG-029 fixed in the final wave — on the first
   run of this check the screen swapped to the picker here). Step 4:
   `p5-check` created and opened; the empty canvas and the Assistant
   greeting show; the header's "Open project in VS Code" link is
   `vscode://file/D:/Projects/Wocai_Opus_5_0/projects/p5-check`.
3. One live Assistant turn, "Remember that I prefer short replies. Then just
   say ok." → reply "Ok.", changelog `remembered (app-wide, not undoable):
   User prefers short replies.`, 2 iterations, 7,267 tokens. The Memory
   drawer's app-wide tab shows the line; `config/assistant-memory.md` holds
   it; a byte compare (nothing printed) confirms the key is in neither the
   memory file nor any file under the project.

Afterwards the check project was deleted through the API, the real config
restored, the dev backend restarted.

### 2. `npm run e2e` — passed

1 passed. The runner removes a lingering `wocai-e2e` container; the backend
under test runs in the dev container on `/tmp/e2e/*` with the mock on
`127.0.0.1:8702`; the only key string is `e2e-not-a-key`.

### 3. A host-side edit through the production image's polling watcher — passed

An agent `probe` created through the API; `agents/probe/soul.md` appended on
the host (a Python write, the same thing an editor does). The history entry
`disk_edit — changed on disk: agents/probe/soul.md` appeared after **1.55 s**;
`POST /history/undo` restored the file (0 lines of the edit left); after a 3 s
settle the log holds exactly agent, disk edit, undo — no echo entry.

### 4. A budget stop — passed

`agents/probe` with `stage_token_budget` 30 and one stage under the live
model. `run.json`: status `failed`, stage `ended_by: budget`, iterations 1,
usage 1,743 tokens, `budget {max_iterations: 40, stage_token_budget: 30}`,
reason "Stopped after spending 1743 tokens, reaching the 30-token budget for
this stage." The run monitor's expanded row reads `✕ 10-think · 1 / 40 calls
· 1,743 / 30 tok · 15s` and the red banner: **"Hard stop — this stage used
1,743 of 30 tokens (its budget). Raise the budget in the agent's settings,
then resume."** The row's links: Report, Files, "Open run folder in VS Code".
(The automated form of this check is
`test_each_way_a_stage_ends_is_recorded` and `stageTimeline.test.ts`.)

### 5. `docker compose down` with a socket attached — passed

A Chromium page on the project (connection badge OPEN) → `docker compose
down` returned in **4.05 s**, exit 0; the badge read CLOSED afterwards.

### 6. The dev reload with a tab attached (BUG-007) — passed

On the rebuilt dev image (the dev container had been running a 3-day-old
image without `--timeout-graceful-shutdown`, which is why the first attempt
wedged as before): a tab on the project, `backend/wocai/api/deps.py`
touched → `Reloading...`, `Application shutdown complete` (uvicorn logs the
`CancelledError: Task cancelled, timeout graceful shutdown exceeded` of the
parked socket — noise, expected), health answers after **5.7 s**, the socket
reconnects (badge OPEN).

## Defects found by the checks

- **BUG-029** (Medium) — the setup screen swapped to the picker after step
  3's save, so step 4 never showed. Fixed in the final wave (`App.tsx`
  latches the setup until `onOpen`/`onSkip`; `setup.ts` `decideSetup` with
  tests); re-checked here.
- The dev image was stale on this machine (not a code defect): `docker
  compose -f docker-compose.dev.yml up` does not rebuild; after a
  `Dockerfile` change, `docker compose -f docker-compose.dev.yml build`.

## Known limits, stated

- The host bind mount delivers no native file events on this machine;
  polling is the default in both compose files (CR-005 delta 2).
- Scripts are not sandboxed (SPEC §11, §16): a stage script can read every
  project and `/data/config`, and has the network.
- The six open Low bugs in `.docs/todo.md` (BUG-005, 024–028).
