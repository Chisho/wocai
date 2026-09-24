# Phase 4 (History) exit test — run record

**Run date:** 2026-09-17 (automated half and the host-mount check)
**Result: PASSED. The three automated tests pass under the fake LLM; the
host-mount check passed with polling and, as on 2026-09-16, native inotify
delivered nothing across the Windows bind mount. One defect found and fixed
(a misattributed conflict message); no discrepancy left open.**

Phase 4's exit criterion (SPEC §15) is: *undo an entire Assistant turn; undo
an edit made in VS Code.* Both are proved end to end through the real HTTP
API — the real store, the history log and blobs, the mirror, the watcher, the
run manager, the loop, both toolsets and real files. Only the two models are
scripted (`backend/tests/fake_llm.py`). No token is spent.

---

## What passed

### 1. The automated exit test — `backend/tests/test_phase4_integration.py`

Three tests. The world they run in is `backend/tests/phase_harness.py`
(`make_world(..., watch=True)`), lifted from the Phase 3 exit test: the app
built by `create_app`, two fake model labels in a real config store with a
distinctive secret, one project with a dropped `source.pdf`, and — new for
this phase — the file watcher started the way the app's lifespan starts it
(minus the startup scan), on native events over the container's own
filesystem.

`test_undo_an_entire_assistant_turn_then_redo_it`. One Assistant turn adds an
agent, three stages, writes its soul, sets its model, wires the PDF in and an
Output out (nine mutating tool calls). It asserts:

- `POST /history/undo-turn` answers `200` with one `Revert` entry whose
  `undo_of` names at least nine entries;
- every file outside `history/` and `assistant/` is back to its pre-turn
  hash, and `canvas.json` is back byte for byte;
- the conversation is still on record — the turn lists as `finished` and
  `transcript.md` has its `## Turn 1` (the transcript is a record, not part
  of the transaction — CR-004 delta 1);
- `history.changed` and `canvas.changed` frames were broadcast, authored by
  the user who pressed undo, not by the turn;
- `POST /history/redo` brings the whole turn back: the tree matches the
  post-turn hashes and `10-extract`, `20-classify`, `30-report` are on disk.

`test_undo_a_turn_whose_agent_ran_needs_the_run_deleted_first`. The same
turn, plus `start_run` and `wait_for_run`; the fake agent runs three stages
and writes `10-items.csv` and `report.md`. It asserts:

- `undo-turn` is **refused** with `409 history_conflict`, and the conflict
  list names `agents/extractor/runs` — the folder the turn created now holds
  a run, which is not undoable (§7.1; CR-004 deltas 4 and 6);
- after `DELETE …/runs/{run_id}` (the explicit escape hatch), `undo-turn`
  succeeds and the tree is back to its pre-turn hashes;
- the run's own entries (`agent_run` author) remain in the log and every one
  reads `reversible: false`.

`test_undo_an_edit_made_in_vs_code`. An agent and a stage are created through
the API; then `rules.md` is overwritten straight on disk, the way an editor
does. It asserts:

- the watcher records a `disk_edit/watcher` entry for exactly that path,
  reversible, and the before-content blob it references **is** the old bytes
  (from the mirror — CR-004 delta 8);
- a `file.changed` frame named the path;
- `POST /history/undo` with `expect` pinned to that entry restores the old
  bytes on disk; `file.changed` and `history.changed` are broadcast;
- 1.2 s later there is still exactly one `disk_edit` entry — the undo's own
  write did not echo back as a new edit;
- the file deleted on disk → the stage node reads `missing` and the watcher
  records the deletion; `undo` → the file is back and the node reads `ok`;
- no file anywhere under the project folder contains the fixture secret.

Run three times in a row after the fix below: `3 passed` each time
(5.7–5.8 s).

### 2. The defect the exit test found — fixed

On its first run the third test failed at the last undo with
`409 history_conflict`. Diagnosis from the log and the envelope: the undo was
posted inside the watcher's 500 ms debounce window, before the deletion had
an entry, so the cursor still pointed at `CreateStage` — whose `rules.md` no
longer matched disk. **The refusal is right** (CR-004 delta 4: an undo whose
target was changed since is refused). Two things were wrong around it:

1. **The engine's attribution lied.** The conflict read *"changed since (by
   user local (undid 1 change(s)))"* — naming the earlier Revert, which had
   left the file at exactly the content the undo expected. `_later_toucher`
   in `backend/wocai/store/revert.py` named the newest logged entry that
   touched the path, whether or not that entry accounts for the bytes on
   disk. Fixed: `_changed_by` names the later entry only when its write
   produced the current content, or when the write was not captured (a
   run's write carries no hash, so it cannot be ruled out); otherwise it
   says *"a change on disk the history has not recorded yet"*. The other
   two conflict kinds (a folder that still holds files; a node that moved
   on) keep `_later_toucher`. Regression test:
   `tests/test_undo_redo.py::test_a_conflict_names_the_unrecorded_disk_change_not_the_last_logged_toucher`.
2. **The test's wait was ahead of the UI.** Its predicate read `GET
   /projects/{id}`, which stats disk and says `missing` the instant the file
   is gone; the UI only learns `missing` from the watcher's own
   `canvas.changed`, which lands together with the entry. The predicate now
   also waits for the deletion's entry — what the UI waits for. No
   assertion changed.

Full suite at the time of this record:

```
docker compose -f docker-compose.dev.yml run --rm backend pytest -q
657 passed, 1 skipped
cd frontend && npm test
89 passed (11 files)
cd frontend && npx tsc -b --noEmit
exit 0, no output
cd frontend && npm run lint
0 errors
```

---

## The manual half — the host bind mount, 2026-09-17

The automated watcher tests run on the container's own filesystem, a real
inotify path. What they cannot prove is the bind mount a user actually edits
through. Checked by hand against the dev stack, project `projects/phase2/`
(the Phase 2 live project, with the five history entries Task 3's check left
there), editing `agents/extractor/soul.md` on the Windows host with a Python
append and polling `GET /api/projects/phase2/history` every 250 ms.

| Mode | Host edit → entry | Undo through the API | Echo |
|---|---|---|---|
| Polling (`WOCAI_WATCH_FORCE_POLLING=1`, 2000 ms — what `docker-compose.dev.yml` sets) | `disk_edit/watcher`, reversible, **2.28 s** | `200`, one `Revert`, the host file back to its original bytes in 0.27 s | none — 6 s later the newest entry is still the Revert |
| Native inotify (`WOCAI_WATCH_FORCE_POLLING=` unset, a temporary container) | **nothing in 15 s** | — | — |

After the native run the file was restored by hand on the host and the
polling container brought back; its startup scan saw the changed mtime, found
the bytes equal to the mirror, and recorded nothing — no false entry.

Same result as Task 3's check on 2026-09-16 (native: nothing in 12 s;
polling: within 2 s). The Windows bind mount delivers no inotify events for
host-side writes, so CR-004 delta 11's polling switch is what makes "undo an
edit made in VS Code" true on this machine, and the dev compose file sets it.
TASK-041 decides the production default.

## What the phase proves

- Every mutation of project content is a history entry; a user's, the
  Assistant's and an editor's carry what it takes to reverse them, captured
  by construction: every handler writes through `Tx`, canvas changes are
  diffed inside `apply`.
- An undo is itself an entry; redo is the undo of an undo; the cursor is
  derived from the log; a conflict is refused and named, and can be skipped.
- Undoability follows the author: a run's writes are on record and never
  reversible; a user's, the Assistant's and an editor's are, wherever they
  landed.
- An Assistant turn is one transaction, undone in one step with everything
  undoable after it; the transcript stays.
- An edit made outside the app becomes an entry with true before-content,
  and undoing it does not echo.

## Known limits

- An undo pressed inside the watcher's debounce window after an unrecorded
  disk change is refused as a conflict; press again.

## Discrepancies

None left open. The one defect found (the conflict attribution) is fixed in
this pass with a regression test. BUG-014 (a revert that fails mid-apply)
stays open from the Task 2 review, for Phase 5 hardening.
