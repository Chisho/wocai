# Phase 9 — Interface Redesign: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wocai gets the interface of SPEC §4 and §6 (CR-010 E1–E10): light, dark and automatic themes with six accents and four text sizes; a new default layout kept on the server per user and project; a collapsed Palette; a Files panel with import; a Console; a Markdown viewer; a chat-style message box with a working spark; pinned projects with a live status.

**Architecture:** The design tokens are generated from `.docs/design-system/tokens.json` into one CSS file; `<html>` carries `data-theme`, `data-accent` and `data-text-size`. Settings that belong to a user (appearance, the Assistant's model, the app-wide memory, pins, layouts) move to a new per-user config store under `config/users/<author id>/`, with the id `local` until Phase 10. The backend gets read routes (folder listing, file index, range read), write commands (a wider import, import from another project, file move, one-entry promote), a fuller `run.log`, turn fields for the context meter, optional prices on a model entry and an app-level WebSocket topic for project status. The frontend is rebuilt panel by panel on those routes.

**Tech Stack:** Python 3.12, FastAPI, pydantic; pytest with the fake LLM (`backend/tests/fake_llm.py`) and the mock server (`backend/tests/mock_openai.py`). React 19, TypeScript, Zustand, dockview, React Flow, CodeMirror 6, react-markdown, `lucide-react` (new); vitest, Playwright.

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) §4 and §6 (amended 2026-10-01, CR-010 E1–E10), the visual reference [`.docs/design-system/`](../design-system/README.md), and the rulings below. The architect's gap report of 2026-10-01 (G1–G27) is the source of the rulings.

## Rulings of 2026-10-01

R1–R5 are the user's rulings. R6–R25 are the architect's recommendations. They apply unless the user changes them when the user reviews this plan. They become CR-011 (one item per ruling).

| # | Gap | Ruling |
|---|---|---|
| R1 | G1, E2 | **Per-user config.** Settings that belong to a user are kept in `config/users/<author id>/`. The author id is `local` until Phase 10, where it becomes the email. Phase 10 changes only what `current_author()` returns. Files: `settings.json` (appearance, Assistant model, pins), `layouts/<project>.json` (the dockview layout and the Palette mode), `assistant-memory.md` (the app-wide memory, moved from `config/`). These are config, not project history: no history entry. The layout is kept per user and project (E2's flagged point, accepted). |
| R2 | G2 | **The Assistant's model is per user.** `AppSettings.assistant_model` is removed. The model picker, Setup step 2 and Settings → Assistant write `PATCH /me/settings`. After the upgrade the user chooses the model one more time. |
| R3 | G4 | **Prices on a model entry.** `ModelEntry.prices` is optional: USD per million tokens for input, cached input and output. The cost is calculated when it is shown (frontend, `costOf`), never stored. With no prices, the cost shows `—`. A budget stays in tokens; `brand.md`'s "$0.50 of $0.50" example changes to tokens. |
| R4 | G6 | **A fuller `run.log`.** Each `run_script` call in an agent run writes its redacted stdout and stderr to `run.log` as continuation lines after the `tool_result` line, the last 4,000 characters of each stream. A script run shows "Running `x.py`…" and then its streams when it ends (the worker does not stream). |
| R5 | G18 | **The design's text scale.** The default caption is 11 px and the Small step is 10 px. This replaces Phase 7's 12 px floor. `canvas/fitOnOpen.ts` is tuned again for the four sizes. |
| R6 | G3 | **The context meter** shows the `prompt_tokens` of the last request of the last turn, as a share of the model's `context_window`; amber from 80 %. With no `context_window`: the token count only, no ring, no amber. Before the first turn: nothing. SPEC "the next request" becomes "the last request". |
| R7 | G5 | **No "Writing" state.** The working indicator has Waiting, Working and Done. The token count updates after each model call. `StateIndicators.md` gets the spark as the second motion. |
| R8 | G7 | **The Console follows `file.changed`.** For the run's `run.log`, `stdout.txt` and `stderr.txt`, each event starts a debounced (250 ms) range read from the last offset. The first load reads the last 256 KiB. No new file, event or server state. |
| R9 | G8 | **Import rules.** Target folders: `files/**`, `agents/*/workspace/**`, `agents/*/workflow/**`; every other folder refuses an import, and the panel's Import is disabled there. Sources from another project: `files/**`, `agents/*/workspace/**`, `agents/*/runs/*/**` except `run.json`. A dropped folder keeps its structure; only its top-level name gets ` (n)`. Files from another project land flat in the target. Caps: 100 MiB per file, 256 MiB and 1,000 files per import (the security-expert can lower them). A canvas drop makes Input nodes; a Files-panel import makes none. ` (n)` naming (`notes (2).md`) for every import. |
| R10 | G9, G13 | **Thumbnails.** Images through `/raw` (lazy, only files ≤ 5 MiB, URL carries `&v=<modified_at>`; with `v` the route sends `Cache-Control: private, max-age=300`). `.py`, `.md`, `.csv`, `.txt`, `.json` show their first 2 KiB through the range read. Other types show a type glyph and the extension. No server thumbnails. |
| R11 | G10 | **Promote** sends `append_output` in `PATCH …/agents/{agent}/settings`; the store appends under the lock, one `UpdateAgentSettings` entry. |
| R12 | G11 | **Rename** is a new `MoveFile` command (an Input node on the path follows it, one entry). **Delete** of a file that an Input node shows removes the node and the file in one entry (`RemoveNode(delete_backing=True)`), after a confirmation. Folders cannot be renamed or deleted in Phase 9. |
| R13 | G12 | Files outside the two scopes (the project root, a stray top-level folder) do not show in the Files panel. The USER-GUIDE says so. |
| R14 | G14 | **Project status.** `GET /projects` carries `status` and `changed_at` for each project. An app-level WebSocket topic sends `project.status`. The line reads "Running · stage 20 (2 of 3) · 1 min", "Failed at stage 30", "Finished · Yesterday", "No runs yet", "Assistant is working…". |
| R15 | G15 | **The accent** marks focus, selection, the running stage, the primary action, links and the active label (`brand.md`'s list). Folder icons, Console tool lines and task-list checkboxes use `text-secondary`. |
| R16 | G16 | **Hover tokens.** `accent-<name>-fill-hover` for the six accents in both themes, and `accent-fill-hover`. Text on an `accent-fill` item uses `text-on-accent`. The contrast test checks both. |
| R17 | G17 | **Generated tokens.** `npm run gen:tokens` writes `frontend/src/design/tokens.css` from `.docs/design-system/tokens.json`; the file is committed (`.docs` is not in the Docker build context). `tokens.test.ts` fails when it is stale. |
| R18 | G19 | Settings → History stays editable (shared settings). `SettingsSheet.md` is corrected. |
| R19 | G20 | **Shortcuts.** Shift+Cmd/Ctrl+O and Cmd/Ctrl+E are tested in Chromium and Firefox in Task 8; a key the browser keeps gets the fallback Alt+Shift+O or Alt+E. Esc stops a turn only when focus is in the Assistant panel. In a maximized file window, Escape first restores, then closes. |
| R20 | G21 | The model picker shows the host of the base URL as the provider (`api.z.ai`). |
| R21 | G22 | **Palette.** Expanded, it docks left of the canvas, right of the Inspector. Enter on Stage or Script adds it to the selected agent; with no agent selected it is disabled and its tooltip says why. Input's click opens the file picker and imports with a node at the canvas center. |
| R22 | G23 | The Markdown viewer's meta line takes "who wrote it" from the loaded history (the last entry that touches the path; a path under `runs/` is "a run"); without an entry it omits "who". The last view per file is kept for the browser session only (`windowStore`). |
| R23 | G24 | "Drag a script onto a stage" is not in Phase 9; `FileManager.md` is corrected. |
| R24 | G25 | Phase 9 builds the empty account slot in the picker header and the Settings sidebar footer, and the `/me` routes keyed by the author id. It does not build SignIn, AccountMenu, the email, Sign out or the allow list (Phase 10). |
| R25 | G26, G27 | The design-system text is corrected (`size-row`'s "Unplaced files", `brand.md`'s `bundle.js`, `Workspace.md` per user and project, `StateIndicators.md` motion). SPEC §3 and §6 already name `projects/<email>/` and `config/users/<email>/`; Phase 9 builds on the single projects root, and that is correct until Phase 10. |

Probe (Task 8, 2026-10-01): not run, because Playwright cannot see the accelerators of a browser. Probe by the user (2026-10-02, Chrome on Windows): Ctrl+E opened the address bar when the focus was outside the Markdown window, and Shift+Ctrl+O started the user's AMD software. The user ruled (X13 in CR-011): keep Cmd/Ctrl+E and catch it at the document while a Markdown window is active; remove the All projects shortcut.

## Global Constraints

- Language of every doc, comment, prompt text, UI string and message you write: ASD-STE100.
- No backward compatibility, no alias, no fallback for an old format, no dead code (`.claude/rules/rules.md`). A replaced component, route, field or CSS variable is deleted in the same task.
- One write path: every project mutation goes through `ProjectStore.apply`. The project store and `wocai.worker` are the only components that touch disk; the per-user config store is part of `wocai/store/` and writes with `_write_atomic` (mode 0600).
- Every path in every new route is confined: `resolve_in_project` plus `confined` (no link followed), fail closed. Store-owned paths (`canvas.json`, `history/`, `assistant/` except `assistant/memory.md`) never show in a listing or index and are never an import source or target.
- Every color is a token. No hex, `rgb()`, `rgba()` or `hsl()` literal outside `frontend/src/design/tokens.css` (`colorLiterals.test.ts`).
- Text meets 4.5:1 on its surface; focus rings, the selected and the running border meet 3:1 — in both themes, with all six accents (`theme.test.ts`).
- Icons: `lucide-react`, stroke width 1.5; each icon-only control has an `aria-label` and a tooltip.
- Motion: only the running-stage pulse and the working spark move without a user action; under `prefers-reduced-motion` neither moves. Under `prefers-reduced-transparency` floating parts use `surface-2`.
- Constants, exactly: `LAYOUT_MAX_BYTES = 65_536`; `INDEX_MAX_ENTRIES = 5_000`; `RANGE_MAX_BYTES = 262_144`; `IMPORT_FILE_MAX_BYTES = 104_857_600`; `IMPORT_TOTAL_MAX_BYTES = 268_435_456`; `IMPORT_MAX_FILES = 1_000`; `THUMBNAIL_MAX_BYTES = 5_242_880` (frontend); `TEXT_HEAD_BYTES = 2_048` (frontend); `RUN_LOG_STREAM_CAP = 4_000` characters; Console debounce 250 ms; layout save debounce 500 ms.
- The user id in a config path is checked with `validate_segment` before use.
- No test spends real tokens or uses the network: the fake LLM and the mock server only. Live checks are manual (Task 14).
- After a backend task that changes a route or a model: `python -m wocai.api.schema > backend/openapi.json`, then `cd frontend && npm run gen:api`, and commit both.
- Tests: backend `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest`; frontend `cd frontend && npm test`, `npm run lint`, `npm run build`, `npm run e2e`.
- A commit after each task, with the `Co-Authored-By` line.

## Review Focus

1. **Import with a name that exists, twice in one request** — two dropped files both named `notes.md` into a folder that has `notes.md`: the result is `notes (2).md` and `notes (3).md`, one history entry, and one Undo removes both. Pinned in Task 4.
2. **Import from another project through a link** — a symlink in the source project's `files/` that points out of that project, or at the target project: refused, nothing written. Pinned in Task 4.
3. **A file window, the Files panel and the Console on a run that is deleted while they are open** — the Console says the run is gone and keeps what it showed; the Files panel refreshes; no uncaught error. Pinned in Task 10.
4. **A hand-edited or corrupt `config/users/local/settings.json` or layout file** — the API answers with a named error for the settings; a bad layout is ignored and the default layout opens (the shell does not crash). Pinned in Task 2 and Task 8.
5. **The model in the Assistant's picker is deleted in Settings** — the delete asks for a replacement because a user uses it; with the replacement, the user's setting changes to it. Pinned in Task 2.

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/wocai/store/user_config.py` | create | `UserConfigStore`: per-user settings, layouts, app-wide memory |
| `backend/wocai/store/config.py` | modify | `AppSettings` loses `assistant_model`; memory methods move out; `ModelEntry.prices` |
| `backend/wocai/api/me.py` | create | `/me/settings`, `/me/pins/{project}`, `/me/layouts/{project}`, `/me/memory` |
| `backend/wocai/api/config.py`, `api/projects.py`, `api/deps.py`, `main.py` | modify | `/config/memory` removed; model delete scans users; project rename/delete move pins and layouts; status |
| `backend/wocai/assistant/service.py`, `assistant/tools.py`, `assistant/prompt.py` | modify | the user's model and memory; `not_on_canvas`/`not_declared` wording; `TurnRecord.model`, `context_tokens` |
| `backend/wocai/store/store.py`, `store/paths.py` | modify | `not_on_canvas`, `not_declared`; listing, index, range read; import from project; `assert_import_target`, `assert_import_source` |
| `backend/wocai/store/commands/files.py`, `commands/canvas.py`, `commands/agents.py`, `store/history.py` | modify | `ImportFiles` wider; `MoveFile`; `append_output` |
| `backend/wocai/api/files.py` | modify | `/listing`, `/index`, `/file/range`, `/import`, `/move`, upload with `into`; `/raw` cache with `v` |
| `backend/wocai/runtime/report.py`, `runtime/loop.py`, `runtime/runs.py`, `runtime/tools.py` | modify | stream continuation lines in `run.log` |
| `backend/wocai/store/transcript.py` | modify | `TurnRecord.model`, `TurnRecord.context_tokens` |
| `backend/wocai/hub.py`, `api/ws.py` | modify | the `user:<id>` topic; `project.status` |
| `backend/tests/*` | create / modify | see each task |
| `.docs/design-system/tokens.json` | modify | hover tokens (R16) |
| `frontend/scripts/gen-tokens.mjs`, `frontend/src/design/tokens.css` | create | generated tokens |
| `frontend/src/design/appearance.ts`, `frontend/src/store/userStore.ts` | create | `<html>` attributes; the user's settings |
| `frontend/src/app.css` | modify | every rule on the new token names; no color block |
| `frontend/src/settings/*`, `frontend/src/setup/*` | modify | the Settings sheet with its sidebar; Appearance; prices; Setup on `/me` |
| `frontend/src/shell/*`, `frontend/src/App.tsx` | modify | default layout, server layout, Reset layout, toolbar, switcher slot |
| `frontend/src/canvas/Palette.tsx`, `canvas/Canvas.tsx` | modify | capsule and expanded mode |
| `frontend/src/files/*` | create | `FileManager`, `FileTree`, `FileTiles`, `FileImport`, `fileScopes.ts` |
| `frontend/src/canvas/UnplacedTray.tsx`, `canvas/unplaced.ts` | delete | replaced by the Files panel |
| `frontend/src/console/*` | create | `Console.tsx`, `parseRunLog.ts`, `useRunLogTail.ts` |
| `frontend/src/runs/RunsPanel.tsx` | create | replaces `RunMonitor.tsx` (deleted) |
| `frontend/src/markdown/*` | create | `Markdown.tsx` (moved from `assistant/`), `MarkdownView.tsx` |
| `frontend/src/assistant/*` | modify / create | `Composer`, `ModelPicker`, `ContextMeter`, `WorkingIndicator`, `TurnFooter` |
| `frontend/src/money.ts` | create | `costOf`, `formatCost` |
| `frontend/src/projects/*` | modify / create | picker with Pinned/All, `ProjectSwitcher`, `status.ts` |
| `frontend/e2e/*` | modify / create | happy path on the capsule; `redesign.spec.ts` |
| `Wocai/SPEC.md`, `Wocai/USER-GUIDE.md`, `.docs/architecture.md`, `.claude/CLAUDE.md`, `.docs/todo.md`, `.docs/todo_done.md`, `.docs/design-system/*` | modify | docs, CR-011 |
| `.docs/plans/phase-9-exit-test.md` | create | exit record |

## Merge decisions

The tasks were written in parallel against one interface contract. These decisions settle what the task writers found. Where a task file and this list differ, this list wins.

| # | Decision |
|---|---|
| D1 | **Every commit is green.** A backend task that regenerates `frontend/src/api/generated.ts` (Tasks 2, 3, 4, 5b, 5c, 6, and 12's removal of `GET /dir`) also makes the smallest frontend edit that keeps `npm test`, `npm run lint` and `npm run build` green (test fixtures, a removed field, a renamed field). The later frontend task replaces that edit with the real feature; its fixture steps then find the edit done. The e2e happy path must pass at the end of each task too (Task 2 keeps the Assistant model readable in the UI until Task 7). |
| D2 | **Contract changes accepted:** `FileRange.end` (the next tail read starts there); `renamed` maps the written path to the asked path; `list_folder` accepts only paths under `files/`, `agents/`, `environment/`; `MoveFile` scope = the import targets, any node type that can live at the new path follows; a folder dropped straight into `agents/<a>/workflow` is refused; a corrupt user settings file → `invalid_config` (409), a layout over the cap → `layout_too_large` (413); `RunManager.held_run_keys()` for the status; the accent variables map by property (`--accent-fill` for fills, `--accent-text` for text, `--accent-ring` for outlines); the dark hover fills are 3–8 % lighter per accent, so that each keeps 4.5:1; `openMinZoom(textSize)` in Task 1 (R5); `userTypes.ts` and the layout client calls in Task 7; `isRecord` replaces `windows/paths.ts` `isRunFile`; `src/files/filesStore.ts` and the `src/ui/*` helpers in Task 9. |
| D3 | Task 12's `providerOf` calls `hostOf` from `settings/modelForm.ts`. There is one URL-host function. |
| D4 | The context meter uses the `context_window` of the last turn's model (`TurnRecord.model`), not of the model chosen now. When the two differ, the tooltip names the turn's model. |
| D5 | A Files-panel delete of a file that any node shows (an Input or a Script) removes that node in the same entry (`RemoveNode(delete_backing=True)`). This widens R12. |
| D6 | The Palette capsule cannot be hidden. The View menu switches the Palette between collapsed and expanded. Task 14 corrects `Palette.md`. |
| D7 | The Markdown raw/rendered choices are cleared when the project changes (a path names a file of one project). |
| D8 | Task 9 moves `shell/Toasts.tsx` to the `.wc-toast` classes and deletes the old `.toast*` rules. Task 14 checks that every `.wc-*` class in `app.css` has a user (no dead CSS at the exit). |
| D9 | SPEC, architecture and user-guide text change in Task 14, in one pass, as in Phases 6–8. A task changes only the docs that its code makes wrong at once (code comments, the docstrings). |
| D10 | `transcript.md` does not show the turn's model; the JSONL record and the API carry it. |
| D11 | `backend/openapi.json` is written in Git Bash with `docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json` (PowerShell's `>` writes UTF-16). |

## The user's review (2026-10-01)

The user approved the plan, took the recommendation on each question, and chose subagent-driven execution.

1. **Escape in Settings:** when the app-wide memory draft has changes, Escape asks "Discard the changes to the memory?" before it closes the sheet (Task 7).
2. **Rename scope:** Rename works only where an import can go (`files/`, `workspace/`, `workflow/`). `agent.json`, `soul.md` and `environment/` files have fixed names and cannot be renamed from the Files panel.
3. **Shortcut fallback:** if the browser keeps both the primary key and the R19 fallback, Task 8's probe stops and asks the user for a key.
4. **R6–R25 and D1–D11** apply as written.

## Task order

The backend tasks (2–6) do not depend on each other or on the frontend tasks, so they can run in parallel with Task 1. The frontend tasks run in one line: each uses names that the one before it adds (the client calls and types of Task 7, the `shortcuts.ts` and panel registry of Task 8, the `filesStore`, `ui/*` helpers and types of Task 9, the run actions of Task 10). Task 14 is last.

| # | Task | File | Agent | Needs |
|---|---|---|---|---|
| 1 | Token layer | [task-01-tokens.md](phase-9-tasks/task-01-tokens.md) | frontend-developer | — |
| 2 | Per-user config store and `/me` routes | [task-02-user-config.md](phase-9-tasks/task-02-user-config.md) | backend-developer | — |
| 3 | Read routes: file marks, listing, index, range read, thumbnail cache | [task-03-read-routes.md](phase-9-tasks/task-03-read-routes.md) | backend-developer | — |
| 4 | Write commands: import, import from project, move, promote | [task-04-write-commands.md](phase-9-tasks/task-04-write-commands.md) | backend-developer | — |
| 5 | Run log streams (5a), turn fields (5b), model prices (5c) | [task-05-runtime.md](phase-9-tasks/task-05-runtime.md) | agent-runtime-specialist | — |
| 6 | Project status and the user topic | [task-06-project-status.md](phase-9-tasks/task-06-project-status.md) | backend-developer | — |
| 7 | Appearance, the Settings sheet and Setup | [task-07-settings.md](phase-9-tasks/task-07-settings.md) | frontend-developer | 1, 2, 5 |
| 8 | Shell: layout, toolbar, Palette capsule | [task-08-shell.md](phase-9-tasks/task-08-shell.md) | frontend-developer | 7 |
| 11 | Markdown viewer | [task-11-markdown.md](phase-9-tasks/task-11-markdown.md) | frontend-developer | 8 |
| 9 | Files panel and import (9a data layer, 9b panel) | [task-09-files.md](phase-9-tasks/task-09-files.md) | frontend-developer | 3, 4, 11 |
| 10 | Console and Runs panel | [task-10-console-runs.md](phase-9-tasks/task-10-console-runs.md) | frontend-developer | 5, 9 |
| 12 | Message box, working spark, turn footer | [task-12-composer.md](phase-9-tasks/task-12-composer.md) | frontend-developer | 10 |
| 13 | Project picker and switcher | [task-13-projects.md](phase-9-tasks/task-13-projects.md) | frontend-developer | 6, 12 |
| 14 | Security review, browser exit test, SPEC CR-011, docs, exit record | [task-14-exit.md](phase-9-tasks/task-14-exit.md) | security-expert, then main session | all |

Each task file has the task's **Files**, **Interfaces** (Consumes / Produces), contract notes, and checkbox steps: the failing tests, the run that shows them fail, the implementation, the suites, the commit. After each task, the code-reviewer agent reviews it before the next task starts (the security-expert too, for the steps a task marks for it).
