# Phase 9 — Interface redesign: exit record

Built on 2026-10-01 on the branch `phase-9`, task by task, with a code review
after each task (a fix round where the review found a defect), one security
review of the whole branch, and its fixes. Plan:
[`phase-9-interface-redesign.md`](phase-9-interface-redesign.md) (rulings
R1–R25, merge decisions D1–D11; its 14 task files are in
[`phase-9-tasks/`](phase-9-tasks/)). Spec deltas: CR-011 in
`.docs/todo_done.md` (applied to `Wocai/SPEC.md` on 2026-10-01; the user
accepted them on 2026-10-26). Visual reference:
[`.docs/design-system/`](../design-system/README.md).

**Status: the automated half passes, and the checks on the user's machine
ran on 2026-10-02** (the last sections). Two checks stay open: the look and
Ctrl+E in Firefox, and a live look at "reduce motion" (TASK-081). Phase 9
is complete when they are recorded here.

## Automated suites

Run on 2026-10-01 on the final tree of the branch, after the fixes of the
final review (the counts before them: 1544 and 1115).

| Suite | Command | Result |
|---|---|---|
| Backend | `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` | 1548 passed, 1 skipped (232 s) |
| Frontend unit | `cd frontend && npm test` | 1120 passed (86 files) |
| Frontend lint | `npm run lint` | clean (no output) |
| Frontend build | `npm run build` | built (only the usual chunk-size notice) |
| Browser | `npm run e2e` | 6 passed (3 in `happy-path.spec.ts`, 3 in `redesign.spec.ts`) |
| Compose | `docker compose config -q`, `docker compose -f docker-compose.dev.yml config -q` | both valid |

No test spends a token or uses the network: the fake LLM, the mock
OpenAI-compatible server and, for the browser, the scripted mock model of
`backend/tests/e2e_backend.py` (the only key is `e2e-not-a-real-key`).

**One transient failure, not explained.** The first `npm test` after the
last CSS edit ended with `1 failed | 1114 passed`. The output did not
survive, so the test is not known. The next ten runs of the same command all
passed (1115 of 1115); the run after the final review passed (1120 of 1120). Treat it as a possible timing flake in one jsdom test,
and look at it if it comes back.

## The browser exit test

`frontend/e2e/redesign.spec.ts`, with the shared helpers moved to
`frontend/e2e/helpers.ts` (the canvas drags, `createProject`, `leaveProject`,
`scriptMockAgent`). It runs against the e2e backend and the mock model. The
selectors use the names the components have (the Settings radios, the
"Not on canvas" filter, the region "Pinned", `data-testid="file-tile-<path>"`;
a dockview tab is found by `.dv-tab` with its text).

| # | What it checks | Result |
|---|---|---|
| 1 | In Settings → Appearance, Dark, Purple and Larger set `data-theme`, `data-accent` and `data-text-size` on `<html>` at once, and a reload keeps them (the values come from the server) | pass |
| 2 | A file imported from the computer into `source-project`, then from that project into `target-project` (Import → From another project), shows in Files under "Not on canvas"; it is dragged onto the canvas (an Input node; it leaves the list); an agent with one stage and one output runs under the mock; the Console shows `10-extract` and "stage finished"; the Runs panel shows "Finished"; the run report is found in the Files panel (Workflow scope, search) and opens in a file window with a rendered heading | pass |
| 3 | A pinned project shows "No runs yet" in the region "Pinned" of the picker; Unpin removes the region | pass |

What the browser test does not show (it is on the manual list): the look in
light and dark, a real OS file or folder drop, the contrast in a real
browser (the contrast itself is `theme.test.ts`, for both themes and all six
accents), and the shortcut keys.

**Finding, ruled and fixed:** the Files filter ("All" or "Not on canvas")
kept its choice when the folder tree moved from the Inputs scope to the
Workflow scope, so the filter read "Not declared" there and hid the run
files. The user ruled that a filter that changes its meaning in silence
misleads, so it goes back to "All" when the scope changes (CR-011 X12, SPEC
§4). `FileManager.tsx` does it, a unit test checks it, and the browser test
now asserts that "All" is checked after the move to `agents/` (it no longer
presses "All").

## Security review (the whole branch)

The security-expert agent (opus) reviewed `git diff main...HEAD` on the
areas the plan named: `ImportFiles` and `ImportFromProject`, `MoveFile`,
the upload caps, the user id in a config path, the layout cap and file
modes, `is_store_owned` in listing, index and range, the `/raw` cache
header, the user topic and the Origin check, redaction before a stream line,
the Markdown `urlTransform` and the project-link resolution.

Result: no Critical or High finding. Two Medium and eight Low findings.

| Id | Finding | Status |
|---|---|---|
| M1 | The upload has no limit on the size of the request body; Starlette keeps an upload in a temporary file before the caps are checked | **Known limit, fix before Phase 10** (TASK-075). Acceptable for one trusted local user. SPEC §11. |
| M2 | A folder listing had no cap | Fixed (`e8dfb09`): 5,000 entries, `truncated`, a note in the panel; tests |
| L1 | A position could be `NaN` or infinite and then wrote an unreadable `canvas.json` | Fixed (`e8dfb09`): finite positions only; tests |
| L2 | A 422 body echoed the input (a mis-shaped `api_key` came back) | Fixed (`e8dfb09`): `loc`, `msg`, `type` only; test |
| L3 | An import could fail in the middle (a name over the file-system limit) after it wrote the first files | Fixed (`e8dfb09`): every name and path is planned before the first write; the limit is 250 characters because of the temp file (`.<name>.tmp`); the ` (n)` stem is shortened; tests |
| L4 | `rules.md` was compared case-sensitively (a bind mount on Windows is not) | Fixed (`e8dfb09`): case-folded; tests |
| L5 | `MoveFile` checks the target and then renames; a script can take the path in between | Known limit (SPEC §11) |
| L6 | Import I/O runs on the event loop | Known limit (SPEC §11) |
| L7 | Two Phase 10 seams: the `project.status` topic and the user id as a path segment (an email) | Known limit; the Phase 10 plan must change both (SPEC §11, `architecture.md`) |
| L8 | The browser walks a dropped folder fully before it checks the caps | Known limit (SPEC §11) |

A scoped re-check by the same agent confirmed M2, L1, L2, L3 and L4 as
addressed. Low findings left open by the re-check: the 250-character limit is
checked at each call site, not at the root (`WriteFile` and `MoveFile` still
allow 251 to 255 characters); the numbering of an import does not case-fold
`taken` names or folder names (a case-insensitive mount only); the listing
cap bounds the response, not the scan; `openapi.json` still lists `input`
and `ctx` in the 422 schema. The final review fixed two more: the truncation
note said "of each folder" where it means each root and had no VS Code hint,
and `ModelEntry` and `ModelRequest` accepted `temperature: NaN`, which made
`models.json` unreadable (see "The final review").

The code reviews of the single tasks found, and the build fixed, among
others: a `MoveFile` that could put a node on a path that another node owns
(`f8a5303`); a resumed run whose first `project.status` frame said
"interrupted", and a status read that could fail a finished run (`9516a26`);
a Settings style that was deleted while a form used it (`3adff37`); a
rendered Markdown view with no focus, so Escape did not work (`c963904`); an
import or search that showed "no file" when the index failed (`be12155`); a
Console stuck on a deleted run, and a budget stop that was shown as success
(`6ff43db`); a switcher whose clock was 30 s old when it opened
(`e756058`).

## Rulings made while the phase was built

They are CR-011 X1–X13 in `.docs/todo_done.md`, in SPEC where they change
behavior: `MoveFile` refuses a path another node owns; Delete is off for
`agent.json`, `soul.md`, a stage's `rules.md` and every `environment/` file;
Delete on each run row; every end that is not "finished" is an error line in
the Console; the folder listing is capped at 5,000 entries; an imported file
name is at most 250 characters; a 422 body has no input; a delete of a file
that a node shows removes the node; the R19 probe was not run (below); two
unused CSS classes were deleted at the exit (`.wc-field-error`,
`.wc-toast .wc-detail`; every other `.wc-*` class in `app.css` has a user).

## The final review

One reviewer (opus) read the whole branch. It found no Critical defect and
four Important ones. The fixes are in the commit "9: final review fixes":

- `GET /projects` failed for all projects when one project had an `OSError`
  (for example no read right on `history/log.jsonl`). `list_projects` now
  logs the project and leaves it out of the list.
- The wording of the always-loaded docs (`.claude/rules/rules.md`,
  `.claude/CLAUDE.md`, two agent files) still named the unplaced-files tray
  and the run monitor. It now names the Files panel, the Runs panel and the
  Console. Also corrected: the count of manual checks in `architecture.md`,
  the sources of the Console and the empty account slot in SPEC §4.
- The Files filter goes back to "All" on a change of scope (above).
- An error toast closed after 5 s, but `Toast.md` (bound by SPEC §4) says it
  stays until closed. An error has no timer now; the pointer over any toast
  stops its timer; the cap of four toasts still drops the oldest.

Cheap minors fixed in the same pass: the truncation notes say what they cap
(each root folder for the index, one folder for the listing) and tell the
user to open the folder in VS Code; the `@` list closes after a send; the
status `started_at` of a live resumed run is `resumed_at`; `temperature` is
finite; the raw U+2028 in `test_run_report.py` is an escape; no comment
names a plan task. The open minors are the follow-up passes TASK-079 and TASK-080 (they replaced TASK-076 on 2026-10-15) and one
bug (BUG-038: a blank number field in Settings saves 0). One more ruling:
a folder dropped on the canvas makes one Input node for each file, at every
depth (SPEC §4 as written); one Undo removes them.

## Minor findings deferred

The task reviews logged small findings that were not fixed in the phase.
None changes a ruling or breaks an invariant. All are in TASK-079 and TASK-080 in
`.docs/todo.md`. The ones a reader may want:

- **Files:** a tree "Close" on an ancestor of the current folder does nothing;
  the Canvas `reveal` is not cleared, so a remount fits the view again; the
  tiles are all Tab stops (up to 1,000; no roving focus); focus is not
  returned after the import sheet closes or a tile is deleted;
  `useScopeIndex` keeps a stale failed state until its retry resolves.
- **Console and Runs:** the tail text is not capped and is parsed again every
  250 ms; run rows are all Tab stops; the Delete button sits inside a list
  option; `.wc-meta` has no style in the run detail; a run resumed in another
  client during an outage stays terminal until its next frame.
- **Composer:** the `@` list stays open after a caret move or a blur; its
  index errors and truncation are silent; the meter disappears while the
  next turn has no usage; the elapsed time is not clamped at 0.
- **Settings:** the price message names no field; a blank page while the user
  load hangs; the memory discard dialog loses focus to the body after Cancel.
  (Blank history and run-default number fields become 0: BUG-038.)
- **Projects and status:** a project that is created, renamed or deleted sends
  no `project.status`, so another tab's list is old until it reconnects
  (TASK-075); `turn_status` is not pruned on a project delete; the status
  list reads all history on its first call.
- **Markdown:** `#anchor` links do nothing (no heading ids); a link to a folder
  opens a window that shows an error.
- **Shell:** any error when the layout is read opens the default layout, and the
  next change then saves over a good layout (plan-mandated).
- **Code:** `canvas/palette.ts` beside `canvas/Palette.tsx` is a confusing name
  pair.

## Commits

`git log --oneline main..HEAD` at the time of writing (28 commits with the
commit of this record; the oldest is first):

```
337052a 9: implementation plan (TASK-074) — rulings R1-R25, merge decisions D1-D11, 14 task files
22ad914 9: generated design tokens: light, dark and automatic themes, six accents, four text sizes, hover fills
2d7b958 9: per-user config store and the /me routes; the Assistant's model and memory per user
682fa34 9: Files panel read routes — listing, index, range read; not_on_canvas and not_declared; /raw cache with v
2008f27 9: import into a folder and from another project, MoveFile, append_output
f8a5303 9: MoveFile refuses a path another node owns
2c65ee1 9: script stdout and stderr in run.log as continuation lines, redacted, last 4000 characters
9ad3335 9: a turn records its model and the prompt tokens of its last call
007185c 9: optional prices on a model entry, in USD per million tokens
c023105 9: project status in GET /projects and project.status on the user topic
9516a26 9: project status — a resumed run is held before its first frame; a status failure never fails a run or a turn
74ef55c 9: user settings store, Settings sheet with Appearance, model prices, Setup on the user's Assistant model
3adff37 9: Settings — restore the key-source radio style; nextIndex in design/roving.ts
9d51fb2 9: shell on the server-kept layout: default layout, Reset layout, toolbar, Palette capsule
1db15d3 9: R19 shortcut probe result: not run, primary keys kept
15bd551 9: Markdown viewer: rendered .md windows with a raw toggle, safe links, one .wc-md style set
c963904 9: Markdown viewer — focus follows the visible pane; Escape and the toggle key work in the rendered view
ffd3b18 9: data layer of the Files panel; canvas drop and promote by append_output; the tray goes
abd91b7 9: the Files panel, its menu and the import from another project
be12155 9: Files — index failures and truncation are shown; Delete is off for fixed-name and environment files
b851c0a 9: the Console tails run.log; the Runs panel replaces the run monitor
6ff43db 9: Console and Runs — a new live run replaces a deleted one; every non-finished end is an error; a stale snapshot never revives a run; Delete on each run
3cbedbe 9: the message box with @, the model picker and the context meter; the working spark; the turn footer
1aaf552 9: the project picker with pins and live status; the project switcher
e756058 9: the switcher clock is fresh when it opens; one .wc-key rule
e8dfb09 9: security fixes — listing cap, finite positions, no input in 422 bodies, import names checked before writes, case-folded rules.md
84f1a58 9: browser exit test (redesign.spec.ts, shared e2e helpers); delete two .wc rules with no user
```

The commit of this record, "9: SPEC CR-011, docs, exit record (manual checks
pending)", follows.

## Pending — the user's checks

These need the user's machine (and, for item 7, the user's approval of the
token spend). Each changes the running app, so each waits for the user. Record
each result here.

1. **Before the upgrade, move the memory file.** Move
   `config/assistant-memory.md` to `config/users/local/assistant-memory.md`
   (create the folder). Without this the app-wide memory is not read (R1; no
   migration code). The commands are in `Wocai/USER-GUIDE.md` ("Upgrading to
   the new interface").
2. **`docker compose up -d --build`.** The setup flow or the picker shows;
   choose the Assistant's model again in Settings → Assistant (R2). Check that
   the moved memory shows in the Assistant section and the Memory drawer.
3. **Look.** Light, Dark and Automatic (switch the OS theme); each accent; each
   text size; the canvas, the dockview parts and a code editor (CodeMirror: the
   search panel and the merge view in dark) follow. With the OS "reduce
   motion" on, the running pulse and the spark do not move. With "reduce
   transparency", the floating parts are solid.
4. **The R19 shortcut probe** in Chromium and in Firefox: Cmd/Ctrl+E (Markdown
   toggle) and Shift+Cmd/Ctrl+O (all projects) reach the page. If a browser
   keeps a key, change that constant in `frontend/src/shell/shortcuts.ts` to its
   Alt form (Alt+E, Alt+Shift+O), as SPEC §4 says. Playwright cannot see a
   browser's own accelerators, so the probe was not run in Task 8.
5. **Keyboard only.** Tab reaches every toolbar control, the Palette capsule,
   the Files tiles and the Composer; each shows a focus ring.
6. **The Files panel with real files.** Import a folder from the computer into
   `files/` (a real folder drop, with sub-folders); import from another
   project; Undo removes the copies; a name clash gives `(2)` and a message;
   check the thumbnails (an image, a `.py`, a `.md`, a `.csv`).
7. **One live agent run** against the user's model (only with the user's
   approval of the token spend): the Console follows it; a crashing script's
   traceback shows as stderr lines; the Runs panel shows the cost when the model
   has prices.
8. **The upload size (M1)** is not tested live; it is fixed before Phase 10.

### Results of 2026-10-02

Run by Claude through the `chrome-devtools` MCP server (Chrome, 1600 × 900)
against the user's production app on `localhost:8700`, after the user's
`docker compose up -d --build`. A test project `exit-9-check` was made for
the checks; the user's own projects were only read (`first-project` was the
source of one import).

| # | Check | Result |
|---|---|---|
| 1 | Move the memory file | Not needed: the user had no `config/assistant-memory.md`. |
| 2 | Upgrade, Assistant model | Pass: the app came up healthy; `/me/settings` holds `assistant_model: zai` and the pin of `first-project`. |
| 3 | Look | Pass, in part: Light, Dark and Automatic apply at once; Automatic follows the OS theme both ways (emulated light → `#ececef`, dark → `#1c1c1e`); Purple and Larger apply and are kept after a reload; the picker, the Settings sheet and the project screen look right in dark. Not checked live: "reduce motion" and "reduce transparency" (the tool cannot emulate them); instead the loaded stylesheet was read: under reduce motion the running pulse of a node and a stage row, the working spark, the live Console cursor and the animated wires do not move, the toast and file-window animations do not run, and every transition is 0.01 ms; under reduce transparency the floating parts are solid. Only the text cursor of a focused code editor still blinks (it follows typing). Not checked: the CodeMirror search panel and merge view. Found: BUG-043. |
| 4 | Shortcut probe | Done by the user in Chrome on Windows: Ctrl+E opened the address bar when the focus was outside the Markdown window; Shift+Ctrl+O started the user's AMD software. The user ruled X13 (CR-011): keep Ctrl+E and catch it while a Markdown window is active; no All projects shortcut. Firefox not checked. |
| 5 | Keyboard only | Pass, with BUG-042: every control shows the accent focus ring except the one-panel group titles and the Assistant's text field; a link-opened window does not take the focus. |
| 6 | Files panel | Pass, with BUG-041: import of four files from the computer (image, `.py`, `.md`, `.csv`) with thumbnails and the "Not on canvas" mark; a second `notes.md` became `notes (2).md` with a message; Undo removed it; the Markdown window opened rendered, raw HTML showed as text, Ctrl+E switched views, a link opened `data.csv`, Escape closed the windows. Import from another project works (only `files/`, `workspace/` and run files offered, no `run.json`), but its file list shows empty lines (BUG-041). A real OS folder drop, done by the user on 2026-10-02: six files became six Input nodes. |
| 7 | Live agent run | Pass, with the user's approval, against `zai`. The Assistant made the agent `checker` (one stage, rules, model, output template) in one turn, and stopped with a clear message to ask the user to put the two input files on the canvas, because the Assistant cannot make an Input node from a file that exists. Both tiles were dragged onto the canvas (two Input nodes). In the second turn the Assistant wired them, started the run and waited: the working indicator showed "Calling wait_for_run…" for the whole 84 s wait (BUG-040 did not happen). The script crashed first (`FileNotFoundError`); the Console showed the full traceback as stream lines after the `run_script` result; the agent fixed its copy, ran it again and finished with the total 3; `10-total.txt` resolved on the canvas. The Runs panel showed the run (Finished, cost `—` because `zai` has no prices), its stage timeline (11 / 40 calls, 31,951 tokens, 86 % cached) and Delete, Report, Log, Show in Files. The turn footer and the context meter ("6.8k tokens", no context window) showed. Found: BUG-044. |

Also confirmed: BUG-039 (the Inspector grows from 246 px to 550 px when the
Palette collapses).

A question for the user, not a bug: the Assistant cannot put a file that
exists in the project on the canvas (its `add_node` refuses an input and
asks the user to drop the file). With the unplaced-files tray gone, the
user must drag the tile from the Files panel. If the Assistant should place
such a file itself (a `PlaceFile` through `add_node`), that is a SPEC §6
change for the user to decide.

The answer: the user approved it on 2026-10-15 (CR-012, Pass 2); the
Assistant now puts a project file on the canvas itself.

### The user's review, 2026-10-26

The user reviewed CR-011 (R6–R25 and X1–X13) in five groups and accepted
each as written; nothing changed. CR-010 and CR-011 are closed (in
`.docs/todo_done.md`). Items 4 and 8 of the list above are settled: X13
replaced the Alt forms of item 4, and M1 is fixed (CR-015, Pass 4).

Still open (TASK-081), for the user's machine:

- **Firefox:** the look in light and dark, and Ctrl+E while a Markdown
  window is active.
- **Reduce motion, live:** with Windows Accessibility → Visual effects →
  Animation effects off, the running stage and the working spark do not
  move.
