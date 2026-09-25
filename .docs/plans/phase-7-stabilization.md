# Phase 7 — Stabilization: implementation plan

Output of TASK-061. Written 2026-09-25 by the controller from `.docs/todo.md`
(every BUG open at the end of Phase 6, TASK-062 to TASK-064, the items
Phase 6's reviews deferred) and a hands-on look at the running app. The user
set the goal the same day: "implement phase 7, our last phase, while doing it
also do a pass on the interface — the windows are still a bit iffy, and the
text is too hard to read in the menus". The user directed that the work go on
without a stop for plan review. The scope rulings below are therefore the
controller's, and they are recorded so that the user can reverse any of them.

## Scope rulings

| Item | Ruling | Why |
|---|---|---|
| BUG-005 hard link | **Accept**, close as "inherent; SPEC §16 sandbox" | Path-based confinement cannot see through a hard link; the honest fix is the §16 per-script sandbox. SPEC §11 already accepts the larger exposure. |
| BUG-024 lockfile | Fix | `backend/requirements.lock` from the runtime stage, installed with `-r`. |
| BUG-025 key in `base_url` | Fix | Refuse a `base_url` with a query string or user-info in `_validate_entry`. |
| BUG-026 formatting-only canvas edit | Fix | Skip on revert when the canvas ops are empty and the parsed graphs are equal. |
| BUG-027 runs at shutdown | Fix | Bounded drain; a cancelled run logs a `run.log` line; the status stays derived. |
| BUG-030 edge with no drawable end | Fix | Canvas banner lists such edges with a delete action. |
| BUG-031 hand-edited `run.json` | Fix | Keep each indexed run's `run.json` mtime; re-read on change. |
| BUG-032 Settings overlay | Fix | `inert` shell and window layer; focus into the overlay. |
| BUG-033 resumed attempts redo work | Fix (runtime), spec deltas as CR-008 | See "Runtime" below. |
| Hand-broken `agent.json` hides Outputs | Fix | The project view carries `template_error`; the node shows it. |
| `list_turns_page` re-reads the transcript | Fix | Read from the end; stop when the page is full. |
| Frontend review leftovers (shared load hook, one `errorMessage`, named CSS colours in the literal test, canvas panel min width, one host-path dialog, in-flight guards, flaky unit test) | Fix | As listed in TASK-061. |
| Browser test cannot drive an OS-level drag | **Accept** | Playwright cannot synthesise a native OS drag; the protected drag-data rule stays covered by unit tests. |
| TASK-062 vision attachments | **Defer** to the post-v1 backlog | Spec change (§6, §8) with no ruling; not stabilization. |
| TASK-063 light theme | **Defer** to the post-v1 backlog | Not confirmed by the user; the readability complaint is answered in the dark theme (below). |
| TASK-064 shortcuts / command palette | **Defer** to the post-v1 backlog | Not confirmed by the user; new feature, not stabilization. |
| Hand checks (vscode link after async save, live smoke, running-agent look) | All three stay **manual** for the user | A live run spends real tokens and must be explicit (rules.md); the browser's user-activation window cannot be automated. |

## Workstreams

The work splits in four streams with separate files, so that A, B and D run
at the same time; C runs after D because both touch the canvas and the
stylesheet.

### A — Backend (backend-developer)

1. BUG-024: `backend/requirements.lock` (pip freeze of the runtime stage's
   install), the Dockerfile installs it with `-r`, then the package with
   `--no-deps`. A short note on how to refresh it.
2. BUG-025: `_validate_entry` refuses a `base_url` with a query, a fragment
   or user-info (`invalid_base_url`, with a message that says why).
3. BUG-026: revert skips an entry whose canvas ops are empty and whose
   parsed before/after graphs are equal, with a note in the result.
4. BUG-027 moved to workstream B at dispatch, because it touches the run
   manager: the lifespan's exit asks `RunManager` to stop, cancels each live
   run, waits at most 5 s, logs a `[stop]` line; `run.json` is not
   rewritten — `interrupted` stays derived.
5. BUG-031: the run index keeps each run's `run.json` mtime; a read whose
   mtime changed re-reads that entry.
6. Agent template error: the project read carries `template_error: str |
   null` for an agent whose `agent.json` does not parse or validate
   (instead of an empty template with no sign). Regenerate
   `backend/openapi.json` and `frontend/src/api/generated.ts`.
7. `list_turns_page`: read `transcript.jsonl` from the end in blocks and stop
   when the page is full.

### B — Runtime (agent-runtime-specialist): BUG-033

1. **Resume context.** A resumed stage's context states the attempt number,
   how the previous attempt ended (`ended_by` and its message) and the run
   folder's file list, with the instruction to check what already exists
   before doing work again.
2. **`read_file` size.** Agent reads return at most a fixed number of
   characters by default (20 000), with optional `offset`/`limit` (lines)
   parameters, and a note in the result when the text is cut and how to read
   the rest.
3. **System prompt.** Call `finish_stage` as soon as "Done when" is met; a
   check that passed is not run again.
4. **Scaffold and Assistant.** The `rules.md` stub's "Done when" names the
   output template's files; the Assistant's prompt says to keep the two in
   sync and to leave the budgets unset unless the user asks for one
   (CR-007: no limit by default).
5. **Per-attempt report line.** The report's closing line gives the
   attempt's own iterations and tokens, and the stage total after it, both
   labelled. `run.json` stays cumulative per stage, and SPEC says so.
6. Loop detection: not added — the run in BUG-033 shows no loop; the
   causes above are fixed instead.

Spec deltas (CR-008): §5 stage context (resume facts), §5 tool table
(`read_file` cap and paging), §5 report line (per-attempt and stage total).

### D — Interface pass (frontend-developer)

Findings from screenshots of the running app (1600×950):

- The canvas opens at zoom 0.5 (fit view), so node text is 5–6 px on screen:
  the largest readability problem. Fit view keeps a readable minimum zoom and
  never zooms in past 1.
- The type scale is small and dim: 10 px and 11 px text in 31 places,
  `--ink-2` at 60 % and `--ink-3` at 52 % white, panel tabs in 11 px
  uppercase with tracking. Raise the base size, set a 12 px floor, brighten
  the secondary inks (AA stays checked by `theme.test.ts`), and set tabs and
  section labels in sentence case.
- File windows open over the palette and stay there; their buttons are
  invisible until hover; the file path is shown twice (title bar and editor
  header). Open new windows cascaded inside the canvas panel's bounds; show
  the file name in the title with the folder dimmed; keep the buttons
  visible; add maximize/restore (button and double-click on the title bar);
  mark the focused window.
- The View menu and other dropdowns: larger rows and a clear hover state.

### C — Frontend stabilization (frontend-developer, after D)

BUG-030, BUG-032, the `template_error` state on the agent node (after A),
a shared load-once hook, one `errorMessage`, named colours in
`colorLiterals.test.ts`, a hard minimum width for the canvas panel, one
host-path dialog at a time and a real anchor for `openVscodeLink`, in-flight
guards on "promote to template" and template saves, and the timing-sensitive
unit test.

## Exit test

- Backend `pytest` and frontend `npm test` pass; `npm run build` and
  `npm run lint` are clean; `npm run e2e` passes.
- Each fixed bug has a test that fails without the fix (where a unit or
  integration test can show it).
- Screenshots of the canvas, a file window and the View menu
  at 1600×950 show node text at a readable size and the window changes.
- The production image builds from the lockfile.
- Manual, left to the user: the `vscode://` link after the host-path
  dialog's async save; a live smoke test against a real model (repeat the
  BUG-033 run with the new resume context).
