# Phase 7 — Stabilization: exit test

Run 2026-09-25 by the controller, against the exit test in
[`phase-7-stabilization.md`](phase-7-stabilization.md). **Passed.** Two checks
stay manual for the user (end of this file).

## Automated

| Check | Result |
|---|---|
| Backend `pytest` (dev container, rebuilt from the lock) | 939 passed, 1 skipped (baseline before Phase 7: 875 passed, 1 skipped) |
| Frontend `npm test` | 495 passed, 44 files |
| Frontend `npm run lint` | exit 0, no warnings (8 `set-state-in-effect` warnings before) |
| Frontend `npm run build` | clean (the existing "chunk larger than 500 kB" notice only) |
| `npm run e2e` | 2 of 2 passed |
| Production image `docker compose build` | built from `backend/requirements.lock` with `--require-hashes`; `pip check` clean; the running container was recreated on it and answered `/api/health` |

The e2e log shows React Flow's "new nodeTypes object" warning. It is not
from this phase: `NODE_TYPES` is a module constant, as at HEAD; React Flow 11
logs it under React's development double render.

## A test for each fixed bug

| Bug | Test (fails without the fix where noted) |
|---|---|
| BUG-024 | the image builds with `--require-hashes` and `pip check` (build-time check) |
| BUG-025 | `test_config_store.py` (query, fragment, user-info, malformed URL), `test_config_api.py` (400, not 500) |
| BUG-026 | `test_undo_redo.py` formatting-only and list-order skips, still a conflict after an unrecorded graph change, dry run and apply agree (checked to fail without the fix) |
| BUG-027 | `test_run_manager.py` stop leaves the run `interrupted` with a `[stop]` line, bounded wait, stop before the first step, no start or resume while stopping; `test_run_api.py` through the real lifespan |
| BUG-030 | `UndrawableEdges.test.tsx`, `edgeAnchors.test.ts` |
| BUG-031 | `test_read_model.py` hand edit, delete and write back, folder before its `run.json`, one stat per run per project read (checked to fail without the fix) |
| BUG-032 | `App.test.tsx` inert shell and window layer, focus in and back |
| BUG-033 | `test_stage_context.py`, `test_run_manager.py` (resume facts, cancel after fail, capped and symlink-free file list, per-attempt figures), `test_agent_tools.py` (window, paging, memory bound under tracemalloc, 50 MB refusal), `test_scaffold.py`, `test_assistant_prompt.py`, `test_run_report.py` |
| Flaky unit test | `FileWindow.test.tsx` regression test for the first-keystroke race (checked to fail with the old passive effect); 18 of 18 runs green under load |

## Interface (screenshots at 1600×950)

Before and after screenshots were taken of the `test` project with every
non-GET request blocked. Findings and results:

- The canvas opened at zoom 0.5 (node text 5–6 px on screen); it now opens
  at 0.8–1 and the node text is 14 px at 100 %.
- Body text 13 → 14 px, 12 px floor, secondary inks 60/52 → 74/60 % white,
  sentence-case tabs and labels; AA contrast still checked by `theme.test.ts`.
- File windows open inside the canvas panel, cascaded; name first and folder
  dimmed; buttons always visible; maximize/restore; the top window marked;
  Escape closes (a dirty window asks). A defect found on the way: every
  window drew at twice its stored position (the entry animation's transform).
- The canvas panel is 740 px at 1600 px (was about 660); nothing is clipped
  from 1024 px up.
- A broken `agent.json` and an undrawable edge were injected into a GET
  response in the browser only, to check the error line on the node, the
  inspector card and the banner.

## Reviews

The code-reviewer agent reviewed the backend (4 warnings) and the frontend
(4 warnings, 8 suggestions); the security-expert agent reviewed the backend
(1 medium: `read_file` built a per-line copy of the whole file, 688 MB peak
for 20 MB; 5 low). Every finding was fixed and re-tested, or answered in the
code (the formatting-only skip treats list order as formatting, documented).

## Left to the user (manual)

1. The `vscode://` link opens after the host-path dialog's asynchronous save
   (the browser's user-activation window cannot be automated).
2. A live smoke test against a real model: repeat the BUG-033 run (a stage
   that extracts an archive, with a low budget, then resume) and check that
   the resumed attempt does not redo the finished work. It spends real
   tokens, so it is not automated.
3. The look of a running agent (glow, animated edges) under a live run.
