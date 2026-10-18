# Pass 5 — Export and import a project: implementation plan

> Note (2026-10-18): CR-017 changed the project limits to 1 GiB in all, 256 MiB a file, and a body limit of 1,032 MiB; the values below are the Pass 5 values.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user export a whole project as one `.zip` that holds only the app's parts and no secret, and import such a file as a new, hidden-staged project in one step, with every rule of the 2026-10-17 security review applied.

**Architecture:** The project store owns all disk work. New store modules hold the file contract (`transfer_format.py`), the export (`export.py`, `keyscan.py`) and the import (`zip_directory.py`, `project_import.py`). One new API module (`api/transfer.py`) holds the four routes and the in-memory export tickets. The export snapshot runs synchronously under the project lock on the event loop. The import extracts in a worker thread into a private staging folder, then one `ImportProject` command moves it to its id under the lock.

**Tech Stack:** Python 3.12, FastAPI 0.141 / Starlette 1.6, pydantic v2, standard `zipfile`; React + TypeScript, Zustand, Vitest (jsdom 27), Playwright.

**Spec:** `.docs/plans/pass-5-project-export-import-design.md` (with its "Security review (2026-10-17)" section); `Wocai/SPEC.md` §3 ("An export…", "A project id never starts with '.'"), §4 (Project picker, Export project, Import project…, canvas interactions), §5 (The project environment: no Sync after an import; export refused while busy), §11 ("Project export and import rails"), §12 (Project import / export), §16.

---

## Global Constraints

These are invariants for every task. A task that seems to need a change here stops and asks.

- **The store is the only disk reader and writer.** Every read of a project file goes through `wocai.store.confined`. The export temp area and the staging folder are store code. No `open()`, no `pathlib` write and no `os` file call in `wocai/api/`.
- **One write path.** The new project becomes visible only through `ProjectStore.apply(ImportProject(...))`. The staging folder is not a project.
- **Path confinement.** No link is followed. The export writes each zip entry from the bytes it read, never from a path. The import writes only into its staging folder.
- **Fail loudly.** One error names the first problem. Names in messages go only through `printable()`, cut to 200 characters.
- **No backward compatibility, no dead code.** When a signature changes (`RequestSizeGuard`, `ImportCaps`, `ProjectStore.__init__`, `_refuse_during_*`), update every caller and test.
- **Docs in ASD-STE100.**

Exact values (do not change them without the user):

| Rule | Value |
|---|---|
| Import: files | at most 5,000 files |
| Import: one file | at most 100 MiB = 104,857,600 bytes (`IMPORT_FILE_MAX_BYTES`) |
| Import: all files | at most 256 MiB = 268,435,456 bytes (`IMPORT_TOTAL_MAX_BYTES`), uncompressed |
| Zip directory | at most 10,000 entries; at most 8 MiB = 8,388,608 bytes; no spanned archive |
| Path in a project | at most 32 levels; at most 1,024 UTF-8 bytes (project-relative, without the `<id>/` prefix) |
| Manifest | `wocai-export.json`, at most 64 KiB = 65,536 bytes |
| Requirements files | at most 256 KiB = 262,144 bytes (`REQUIREMENTS_CAP_BYTES`), UTF-8 |
| Export token | 128 bits (`secrets.token_hex(16)`, 32 lowercase hex), single use, valid 600 s (10 minutes), bound to the author id |
| Export concurrency | one export per project, two for the app |
| Import concurrency | one import at a time |
| Modes | imported files 0644, folders 0755 (set with `os.fchmod`, not from the umask, never from the zip) |
| Export temp area | `/tmp/wocai-exports/` in the app container (`Settings.exports_root`, `WOCAI_EXPORTS_ROOT`), files from `mkstemp` (0600) |
| Staging | `/data/projects/.wocai-staging/<32 hex>/` (`STAGING_DIR = ".wocai-staging"`), made with an exclusive `mkdir` |
| Import body limit | import cap + 8 MiB = 276,824,064 bytes (264 MiB), POST `/api/project-imports` only |
| Other body limits | unchanged: upload route 256 MiB + 1 MiB; every other route 32 MiB |

Error codes (new ones are plan names; add each to `main._STATUS_FOR_CODE` in the task that first raises it):

| Code | Status | When |
|---|---|---|
| `import_refused` (new) | 400 | not a zip, not a Wocai export, an unknown format version, a refused entry, a refused content |
| `import_too_large`, `import_too_many` (exist) | 413 | a limit of the import |
| `import_busy` (new) | 409 | a second import while one runs |
| `request_too_large` (exists) | 413 | the body guard |
| `export_refused` (new) | 409 | a key in a file, a user-info URL, a content that an import would refuse, the model settings cannot be read |
| `export_busy` (new) | 409 | the project's export streams now, or two exports wait in the app |
| `export_no_space` (new) | 507 | too little free space in the export area |
| `run_in_progress`, `environment_busy`, `turn_in_progress` (exist) | 409 | export while busy; the message names what to wait for |
| `forbidden_origin` (exists) | 403 | a cross-site download |
| `not_found` (exists) | 404 | an unknown, used, expired or foreign token |

## Decisions

### I2 — may the export snapshot hold the project lock across a thread? **No.**

`ProjectStore._hold` says that nothing suspends inside the lock. `apply`, `undo`, `redo` and `_revert` depend on this. `undo` and `redo` read the cursor and check `expect` before the lock, and `_revert` builds the `later` list before `apply`. Today an `asyncio.Lock` that is free is acquired with no suspension, so no command waits and no read becomes stale. If an export holds the lock across `await asyncio.to_thread(...)`, other commands queue at the lock. An undo that read its cursor before a queued UI command could then revert with a stale `expect` and a stale `later` list. The result is a wrong revert or a conflict that the check does not see.

**Design used (option A):** the snapshot runs **synchronously under the lock on the event loop**. `export_snapshot` acquires the lock (with no suspension), then does the walk, the free-space check, the reads, the key scan and the zip write with no `await`. The zip uses `ZIP_DEFLATED` with `compresslevel=1`, so the cost is mostly I/O. The download then streams the temp file from Starlette's thread pool, with no lock.

**What it costs:** the app answers no other request while the snapshot runs. This is the same kind of limit as the known limit for file imports in SPEC §11. Estimate: about 1–3 s for an importable project (≤ 256 MiB), and more, in proportion, for a larger one. The refusal at more than 50,000 entries (spec delta S4) bounds the walk. A later pass can change to option C below, which runs in a thread with no lock, if this cost becomes a problem.

Options I did not choose:

- **B:** hold the lock in a thread and move every pre-lock read of `undo`/`redo` inside the lock. This changes the core write path, so it has the highest risk.
- **C:** a read with no lock in a thread, plus a per-project write counter that `apply` increments. If the counter changed during the read, retry once, then refuse. There is no stall, but an export can fail when a run starts during it, and the SPEC text ("under the project lock") must change.

### Other plan-level choices

- The import extraction runs in a thread and holds no lock. The staging folder is private. The move to the id is one synchronous `apply` (L1).
- The staging folder gets the watcher's mirror (I1). The thread builds it, so the event loop does not hash the files.
- **H1 enforcement:** the import writes `requirements.txt` without its first line when that line is the pins header (`PINS_HEADER` + 64 hex + LF). The state then reads `stale` ("Not synced"). A run start then refuses and tells the user to press Sync. It does not auto-install the sender's pins at `not_built` (spec delta S1).
- **Every export must import.** The export refuses what an import refuses because of content, and it only warns about the size and count limits (spec delta S5).
- The export writes `canvas.json` and each `agent.json` again from the parsed model: `canvas_text`, and `settings_text` with every pin `null`. Unknown fields therefore never go out.
- The script count of M5 comes from the zip directory, which the browser reads before the upload (spec delta S8).

## Review Focus

These are the five failure modes most likely to bite a user that no existing test covers. Each one gets a test in its owning task.

1. **An export that its own import refuses** (the round trip breaks: unknown fields, a DEL character, names equal after folding, an empty folder, a pinned Output, Unicode names). Test: `test_every_export_of_an_odd_but_valid_project_imports` (Task 8).
2. **A cancelled or dropped import upload leaves a staging folder or a stuck "import busy" flag**, because the thread continues after the coroutine was cancelled. Test: `test_a_cancelled_import_stops_its_thread_and_leaves_no_staging_folder` (Task 8).
3. **The sender's pins install with no Sync.** A header that matches makes the state `not_built`, and a run start installs from it (SPEC §5). Test: `test_an_imported_requirements_txt_reads_stale_and_a_run_start_refuses` (Task 9).
4. **The watcher records the whole import as disk edits** (polling mode, or the startup scan), so the user sees 1,000 "disk edit" entries. Test: `test_the_import_makes_no_watcher_entry_live_or_at_startup` (Task 8).
5. **The export temp file leaks, or the user is locked out for 10 minutes** after a closed dialog or a dropped download (the limit of two for the app). Tests: `test_a_dropped_download_removes_the_file` and `test_a_cancelled_export_frees_its_slot` (Task 5).

## File Structure

Create:

| File | Responsibility |
|---|---|
| `backend/wocai/store/transfer_format.py` | The export file's contract, shared by export and import: `ExportManifest`, the allow-list `app_part`, `segment_refusal`, `path_refusal`, and the limit constants. |
| `backend/wocai/store/keyscan.py` | `KeyScanner`: searches streamed bytes for the configured keys, with overlap between blocks; it never shows a key. |
| `backend/wocai/store/export.py` | `plan_export` (the allow-list walk through `confined`), `write_export` (the zip from read bytes), `ExportArea` (`/tmp/wocai-exports/`), `ExportFacts`. |
| `backend/wocai/store/zip_directory.py` | `read_zip_directory`: the end-of-central-directory and zip64 check before `ZipFile()` (M1). |
| `backend/wocai/store/project_import.py` | `plan_import` (names, types, allow-list, manifest, content, limits), `stage_import` (confined streaming writes, mirror), `forbid_unknown`, `ImportResult`. |
| `backend/wocai/api/transfer.py` | `POST /projects/{id}/export`, `GET /exports/{token}`, `DELETE /exports/{token}`, `POST /project-imports`; `ExportTickets`. Its own module: `projects.py` stays the lifecycle module, and the four routes plus the tickets are about 250 lines. |
| `backend/tests/zip_helpers.py` | `make_zip`, `patch_bytes`, `with_eocd`: hostile zips for the tests. |
| `backend/tests/test_export_plan.py`, `test_key_scan.py`, `test_export_snapshot.py`, `test_export_api.py`, `test_zip_directory.py`, `test_import_plan.py`, `test_project_import.py`, `test_import_api.py` | One test file per unit. |
| `frontend/src/projects/ExportProject.tsx` (+ `.test.tsx`) | `ExportProjectButton` and the export dialog (facts, warnings, refusal, Download, Cancel). |
| `frontend/src/projects/ImportProject.tsx` (+ `.test.tsx`) | `ImportProjectButton`, the file input and the confirm dialog with the "code from its sender" sentence and the script count. |
| `frontend/src/projects/zipDirectory.ts` (+ `.test.ts`) | `readZipNames(blob)`, `countScripts(names)`: reads the zip directory in the browser. |
| `frontend/src/projects/transferText.ts` (+ `.test.ts`) | The pure text: `leftOutNote`, `exportFactsLines`, `importedMessage`. |
| `frontend/e2e/project-transfer.spec.ts` | Export, import, the new project shows "Not synced". |

Modify:

| File | Change |
|---|---|
| `backend/wocai/store/paths.py` | `STAGING_DIR`; `validate_project_id` refuses a leading "."; `printable_cut`. |
| `backend/wocai/store/store.py` | `project_ids` leaves out dot folders; `exports_root` and `self.exports`; `export_snapshot`; `import_project`, `_stage`, `_new_staging`, `_remove_staging`, `sweep_staging`, `_importing`; the `ImportProject` branch in `apply`. |
| `backend/wocai/store/confined.py` | `create_file`, `make_folder` (exclusive, exact modes). |
| `backend/wocai/store/canvas.py` | `canvas_text(canvas)`; `write_canvas` uses it. |
| `backend/wocai/store/commands/agents.py` | `settings_text(settings)`; the write at line ~569 uses it. |
| `backend/wocai/store/commands/files.py` | `ImportCaps(max_files=...)`; `ImportProject`, `_import_project`, `numbered_project_id`. |
| `backend/wocai/store/commands/__init__.py` | Export `ImportProject`. |
| `backend/wocai/store/config.py` | `ConfigStore.key_scanner()`. |
| `backend/wocai/settings.py` | `exports_root`. |
| `backend/wocai/api/__init__.py`, `api/deps.py` | Register `transfer.router`; `get_exports`. |
| `backend/wocai/api/projects.py` | `_refuse_during_sync` and `_refuse_during_turn` take the action words. |
| `backend/wocai/api/guard.py` | `_PROJECT_IMPORT_ROUTE`, `ZIP_MARGIN_BYTES`, `RequestSizeGuard(project_import_limit=...)`. |
| `backend/wocai/main.py` | New codes; the store's `exports_root`; `app.state.exports`; the lifespan sweeps; the guard parameter. |
| `backend/openapi.json`, `frontend/src/api/generated.ts` | Regenerated in Tasks 5 and 9. |
| `frontend/src/api/types.ts`, `frontend/src/api/client.ts` | The views and four calls. |
| `frontend/src/projects/ProjectPicker.tsx` (+ test), `frontend/src/App.tsx` (+ `App.test.tsx`), `frontend/src/app.css` | The buttons and the dialogs. |
| `.docs/architecture.md`, `Wocai/USER-GUIDE.md`, `.claude/CLAUDE.md`, `.docs/todo.md`, `.docs/todo_done.md` | Task 13. |

Why there is no separate openapi task (the suggested step 9): `test_openapi_dump.py` and `generated.test.ts` fail as soon as a route changes. So each route task (5 and 9) regenerates both files in its own commit. Why there is no separate client task: each UI task adds the calls it uses.

---

## Task 1 — A project id never starts with "." (H2)

**Files**
- Modify `backend/wocai/store/paths.py` (add a constant near line 43; `validate_project_id` at lines 318–329).
- Modify `backend/wocai/store/store.py` (`project_ids`, lines 767–776).
- Test `backend/tests/test_paths.py`, `backend/tests/test_project_lifecycle.py`, `backend/tests/test_watcher.py`.

**Interfaces**
- Produces `STAGING_DIR: str = ".wocai-staging"` in `paths.py`.
- Produces: `validate_project_id(project_id: str) -> str` raises `PathError("invalid_name", f"{project_id!r} starts with a dot; the app keeps such names for itself")`.
- Produces: `ProjectStore.project_ids()` leaves out every entry whose name starts with ".".
- Consumes `slugify` (no change: it never makes a dot).

- [ ] Write the failing tests:
```python
# test_paths.py
@pytest.mark.parametrize("bad", [".wocai-staging", ".hidden", ".x-2"])
def test_a_project_id_never_starts_with_a_dot(bad):
    with pytest.raises(PathError) as exc:
        validate_project_id(bad)
    assert exc.value.code == "invalid_name"

def test_slugify_never_makes_a_dot():
    assert slugify(".hidden project") == "hidden-project"

# test_project_lifecycle.py
async def test_project_ids_leave_out_a_folder_that_starts_with_a_dot(store):
    await store.apply(CreateProject(name="alpha"), USER)
    hidden = store.projects_root / STAGING_DIR
    hidden.mkdir()
    (hidden / "canvas.json").write_text('{"version": 2}', encoding="utf-8")
    assert store.project_ids() == ["alpha"]
    with pytest.raises(PathError) as exc:
        store.project_root(STAGING_DIR)
    assert exc.value.code == "invalid_name"

async def test_the_api_does_not_read_the_staging_folder_as_a_project(client):
    response = await client.get("/api/projects/.wocai-staging")
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_name"

# test_watcher.py
async def test_an_edit_in_the_staging_folder_is_no_entry(world):
    store, root, events, *_ , watcher, _ = world
    path = root.parent / STAGING_DIR / "ab" * 16 / "files" / "a.txt"  # write it with mkdir(parents=True)
    ...
    before = len(events)
    await watcher._handle({(Change.added, str(path))})
    assert len(events) == before
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_paths.py::test_a_project_id_never_starts_with_a_dot tests/test_project_lifecycle.py::test_project_ids_leave_out_a_folder_that_starts_with_a_dot -q`. Expect: they fail.
- [ ] Implement. In `validate_project_id`, add the dot check before `validate_segment`. In `project_ids`, add `and not entry.name.startswith(".")`. The watcher needs no change: `_reconcile` already returns on a `PathError` from `validate_project_id`.
- [ ] Run the four tests again, then all of `tests/test_paths.py tests/test_project_lifecycle.py tests/test_watcher.py`. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/paths.py backend/wocai/store/store.py backend/tests/test_paths.py backend/tests/test_project_lifecycle.py backend/tests/test_watcher.py` — message: `Pass 5 T1: a project id never starts with a dot; .wocai-staging is not a project (H2)`.

## Task 2 — The export plan: the allow-list walk (H3, I4, M4 export side)

**Files**
- Create `backend/wocai/store/transfer_format.py`.
- Create `backend/wocai/store/export.py` (the plan part only).
- Modify `backend/wocai/store/paths.py` (add `printable_cut` after `printable`, line ~146).
- Test `backend/tests/test_export_plan.py`.

**Interfaces**
- `paths.printable_cut(relpath: str, limit: int = 200) -> str` returns `printable(relpath)`, cut to `limit` characters with "…" at the end.
- `transfer_format`:
  - `EXPORT_MANIFEST = "wocai-export.json"`, `EXPORT_FORMAT = "wocai-project"`, `EXPORT_VERSION = 1`.
  - `PROJECT_IMPORT_MAX_FILES = 5_000`, `ZIP_MAX_ENTRIES = 10_000`, `ZIP_MAX_DIRECTORY_BYTES = 8_388_608`, `ZIP_MARGIN_BYTES = 8_388_608`.
  - `PATH_MAX_DEPTH = 32`, `PATH_MAX_BYTES = 1_024`, `MANIFEST_MAX_BYTES = 65_536`, `REQUIREMENTS_MAX_BYTES = REQUIREMENTS_CAP_BYTES`, `PARSED_FILE_MAX_BYTES = 8_388_608` (canvas.json and agent.json are read whole to parse them; plan value).
  - `EXPORT_MAX_ENTRIES = 50_000` (spec delta S4).
  - `class ExportManifest(BaseModel)`: `model_config = ConfigDict(extra="forbid")`; `format: Literal["wocai-project"]`; `version: int`; `project: str = Field(max_length=250)`; `exported_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")`; `app: str = Field(pattern=r"^[0-9A-Za-z.+-]{1,64}$")`.
  - `segment_refusal(segment: str) -> str | None`: the reason the export leaves out (or the import refuses) one name. It refuses a name that fails `validate_segment`, starts with ".", is `__pycache__`, `is_temp_path(segment)`, or holds chr(127).
  - `path_refusal(relpath: str) -> str | None`: more than 32 parts, or more than 1,024 UTF-8 bytes.
  - `app_part(parts: tuple[str, ...], kind: Literal["file", "dir"]) -> bool`: the exact allow-list (case-sensitive). Root: `canvas.json` (file), `files`, `agents`, `environment` (dirs). `agents/<a>` is a dir. In `agents/<a>/`: `soul.md`, `agent.json` (files), `workflow`, `workspace` (dirs). Below `workflow/` and `workspace/`, anything. Below `files/`, anything. In `environment/`: `requirements.in`, `requirements.txt` (files).
- `export.py`:
  - `class ExportEntry(NamedTuple)`: `relpath: str`, `kind: Literal["file", "dir"]`, `size: int`.
  - `class ExportPlan(NamedTuple)`: `entries: list[ExportEntry]` (parents before children), `left_out: int`, `content_bytes: int`, `files: int`.
  - `plan_export(root: Path) -> ExportPlan`. It walks with `confined.listdir` only (it never enters a link). A left-out folder counts as one name and is not entered. A link, FIFO, device or socket in a part that goes out is left out and counted. A name outside the app's parts is not counted. It raises `PathError("export_refused", …)` for: `canvas.json` missing or not a regular file; two paths equal after `unicodedata.normalize("NFC", p).casefold()` (both named through `printable_cut`); a `path_refusal`; more than `EXPORT_MAX_ENTRIES` entries examined.

- [ ] Write the failing tests (fixture: a store, project `demo`, agent `x`, stage `a`; extra files are written straight to disk):
```python
async def test_the_plan_holds_only_the_apps_parts(demo):
    # files/a.txt, agents/x/workspace/w.py, plus: notes.txt, agents/x/extra.txt,
    # agents/x/runs/r1/out.md, assistant/memory.md, environment/logs/l.log, environment/extra.txt
    plan = plan_export(root)
    rels = {e.relpath for e in plan.entries}
    assert {"canvas.json", "files/a.txt", "agents/x/soul.md", "agents/x/agent.json",
            "agents/x/workflow/10-a/rules.md", "agents/x/workspace/w.py",
            "environment/requirements.in"} <= rels
    assert not any(r.startswith(("history", "assistant", "agents/x/runs", "environment/logs"))
                   or r in ("notes.txt", "agents/x/extra.txt", "environment/extra.txt") for r in rels)
    assert plan.left_out == 0

async def test_dot_names_pycache_and_temp_names_are_left_out_and_counted(demo):
    # files/.env, files/.git/HEAD + files/.git/config, agents/x/workspace/__pycache__/m.pyc,
    # files/a.txt~, files/b.tmp, files/d\x7f.txt
    assert plan_export(root).left_out == 6   # .git counts once (I4)

async def test_a_name_the_app_cannot_use_is_left_out_and_counted(demo):  # files/"a:b.txt"
    assert plan_export(root).left_out == 1

@pytest.mark.parametrize("make", ["link_to_config", "link_to_other_project", "folder_link", "fifo"])
async def test_a_link_or_a_special_file_is_left_out_and_never_entered(demo, tmp_path, make):
    # link_to_config: agents/x/workspace/keys -> <tmp>/config/models.json
    # link_to_other_project: files/other -> <projects>/other/files
    # folder_link: agents/x/workspace -> <tmp>/config ; fifo: os.mkfifo(files/pipe)
    plan = plan_export(root)
    assert plan.left_out == 1
    assert all("keys" not in e.relpath and "other" not in e.relpath for e in plan.entries)

async def test_names_equal_after_folding_refuse_the_export(demo):  # files/Report.md + files/report.md
    with pytest.raises(PathError) as exc: plan_export(root)
    assert exc.value.code == "export_refused" and "files/Report.md" in exc.value.message

async def test_names_equal_after_nfc_refuse_the_export(demo):  # "files/\u00e9.txt" + "files/e\u0301.txt"

async def test_a_path_deeper_than_32_levels_refuses_the_export(demo)
async def test_a_path_longer_than_1024_bytes_refuses_the_export(demo)
async def test_too_many_entries_refuse_the_export(demo, monkeypatch):  # transfer_format.EXPORT_MAX_ENTRIES = 5
async def test_a_missing_canvas_json_refuses_the_export(demo)
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_export_plan.py -q`. Expect: import errors / fails.
- [ ] Implement the signatures above. Read every limit through the module (`transfer_format.EXPORT_MAX_ENTRIES`) so a test can monkeypatch it.
- [ ] Run again. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/transfer_format.py backend/wocai/store/export.py backend/wocai/store/paths.py backend/tests/test_export_plan.py` — message: `Pass 5 T2: the export plan walks only the app's parts and follows no link (H3, I4, M4)`.

## Task 3 — The key scan on bytes (M3)

**Files**
- Create `backend/wocai/store/keyscan.py`.
- Modify `backend/wocai/store/config.py` (add `key_scanner` after `contains_secret`, line ~333).
- Test `backend/tests/test_key_scan.py`.

**Interfaces**
- `class KeyScanner`: `__init__(self, keys: Iterable[str])` stores the keys as UTF-8 bytes in a private tuple. `new_file(self) -> FileScan`. `__repr__` gives only the count (`"KeyScanner(2 keys)"`).
- `class FileScan`: `feed(self, block: bytes) -> bool`. It returns True when a key is in the bytes fed so far. It searches `tail + block` and keeps a tail of `max(len(key)) - 1` bytes.
- `ConfigStore.key_scanner(self) -> KeyScanner` uses `self._keys()` (inline keys and `api_key_file` keys). It does not catch the `PathError` that `_read_models` raises: the scan fails closed.

- [ ] Write the failing tests:
```python
KEY = "sk-test-0123456789abcdef"

@pytest.mark.parametrize("cut", range(1, len(KEY)))
def test_a_key_cut_over_two_blocks_is_found(cut):
    scan = KeyScanner([KEY]).new_file()
    data = b"xx" + KEY.encode() + b"yy"
    assert scan.feed(data[: 2 + cut]) is False
    assert scan.feed(data[2 + cut:]) is True

def test_bytes_without_a_key_give_no_hit()
def test_each_file_starts_with_no_tail():  # end of file 1 + start of file 2 make the key -> no hit
def test_the_scanner_never_shows_a_key():
    assert KEY not in repr(KeyScanner([KEY]))
def test_the_config_scanner_holds_inline_and_file_keys(tmp_path)   # two models; both found
def test_the_config_scanner_fails_closed_when_models_json_does_not_parse(tmp_path):
    with pytest.raises(PathError): ConfigStore(config_root=tmp_path).key_scanner()
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_key_scan.py -q`. Expect: fail.
- [ ] Implement.
- [ ] Run again. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/keyscan.py backend/wocai/store/config.py backend/tests/test_key_scan.py` — message: `Pass 5 T3: a key scanner over streamed bytes, keys never shown (M3)`.

## Task 4 — The export writer and the snapshot under the lock (M3, L2 store side, I2, pins)

**Files**
- Modify `backend/wocai/store/export.py` (add `ExportFacts`, `write_export`, `ExportArea`, `ExportSnapshot`).
- Modify `backend/wocai/store/canvas.py` (`canvas_text`; `write_canvas`, lines 134–151, uses it).
- Modify `backend/wocai/store/commands/agents.py` (`settings_text`; line ~569 uses it).
- Modify `backend/wocai/store/store.py` (`__init__` at lines 743–759; add `export_snapshot` near `import_from_project`).
- Test `backend/tests/test_export_snapshot.py`.

**Interfaces**
- `canvas_text(canvas: Canvas) -> str` = `canvas.model_dump_json(indent=2, exclude_none=True)`.
- `settings_text(settings: AgentSettings) -> str` = `settings.model_dump_json(indent=2) + "\n"`.
- `class ExportFacts(BaseModel)`: `zip_bytes: int`, `content_bytes: int`, `files: int`, `left_out: int`, `importable: bool`, `warnings: list[str]`.
- `write_export(root: Path, project_id: str, plan: ExportPlan, out: BinaryIO, scanner: KeyScanner, *, app_version: str, now: str) -> ExportFacts`.
  - Zip entries are `<project_id>/<relpath>`. Folders are folder entries (`external_attr = (0o40755 << 16) | 0x10`). Files have `external_attr = 0o100644 << 16`. Every `date_time` is `now`. `ZIP_DEFLATED`, `compresslevel=1`. The manifest goes first.
  - Each file is read through `confined.open_file` in 64 KiB blocks. Each block goes to `scan.feed` and to `zf.open(info, "w", force_zip64=size >= 1 << 31)`.
  - `canvas.json` is written as `canvas_text(read_canvas(root))`. Each `agent.json` is written as `settings_text(...)` with every `pin` set to `None`. Both are read at most `PARSED_FILE_MAX_BYTES`. A file that does not parse raises `export_refused` with the file name and the pydantic detail.
  - `environment/requirements.in` and `.txt`: more than `REQUIREMENTS_MAX_BYTES`, not UTF-8, or a match of `_URL_USERINFO = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/@]+@")` raises `export_refused` and names the file.
  - A key hit raises `PathError("export_refused", f"{printable_cut(rel)} holds a configured API key. Remove the key from the file, then export.")`. The message never holds the key.
  - Warnings (exact text):
    - "This project is larger than 256 MiB. Another Wocai cannot import it."
    - "This project holds more than 5,000 files. Another Wocai cannot import it."
    - "This project holds more than 10,000 files and folders. Another Wocai cannot import it."
    - "{name} is larger than 100 MiB. Another Wocai cannot import it." (the first such file only)
    - "The export file is larger than 264 MiB. Another Wocai cannot import it."
    - Build each number from the constants. `importable` is True when no warning applies.
- `class ExportArea`:
  - `__init__(self, root: Path)` makes nothing yet.
  - `create(self) -> tuple[str, BinaryIO]`: `mkdir(mode=0o700, exist_ok)`, refuse a link at the root, then `mkstemp(dir=root, prefix="export-", suffix=".zip")` (0600).
  - `open(self, name: str) -> BinaryIO`, `size(self, name: str) -> int`, `remove(self, name: str) -> None` (a missing file is fine), `free_bytes(self) -> int` (`shutil.disk_usage`), `sweep(self) -> int`.
  - Every name must match `^export-[a-z0-9_]+\.zip$` and is opened with `O_NOFOLLOW`.
- `class ExportSnapshot(NamedTuple)`: `name: str`, `facts: ExportFacts`.
- `ProjectStore.__init__(…, exports_root: Path = DEFAULT_EXPORTS_ROOT)` with `DEFAULT_EXPORTS_ROOT = Path("/tmp/wocai-exports")`; `self.exports = ExportArea(exports_root)`.
- `async def export_snapshot(self, project_id: str, scanner: KeyScanner, *, app_version: str) -> ExportSnapshot`:
  - `async with self._hold((project_id,))`, then all synchronous with no `await` (comment: the `_hold` rule, I2).
  - Order: `plan_export`, then the free-space check (`content_bytes + 4096 * len(entries) + 64 MiB`, else `PathError("export_no_space", "There is not enough free space for the export file. Free space in the app container, then export.")`), then `create`, then `write_export`. Any exception removes the temp file.

- [ ] Write the failing tests (fixture: store with `exports_root=tmp_path / "exports"`):
```python
async def test_the_zip_has_one_root_folder_and_the_manifest(demo):
    names = ZipFile(path).namelist()
    assert names[0] == "wocai-export.json"
    assert all(n.startswith("demo/") for n in names[1:])
    manifest = json.loads(ZipFile(path).read("wocai-export.json"))
    assert set(manifest) == {"format", "version", "project", "exported_at", "app"}
    assert (manifest["format"], manifest["version"], manifest["project"]) == ("wocai-project", 1, "demo")

async def test_every_pin_is_null_in_the_export_and_the_source_does_not_change(demo)
async def test_files_are_0644_and_folders_0755_and_empty_folders_go_out(demo)   # "demo/agents/x/workspace/" present
async def test_the_export_never_holds_history_assistant_runs_or_logs(demo)
async def test_a_file_that_holds_a_key_refuses_the_export_and_leaves_no_temp_file(demo):
    with pytest.raises(PathError) as exc: await store.export_snapshot("demo", KeyScanner([KEY]), app_version="0.1.0")
    assert exc.value.code == "export_refused" and "files/notes.md" in exc.value.message
    assert KEY not in exc.value.message and list((tmp_path / "exports").iterdir()) == []
async def test_a_key_across_a_block_edge_is_found(demo)          # 65_531 bytes of padding, then KEY
async def test_a_requirements_url_with_a_user_name_refuses_the_export(demo)  # "pkg @ https://u:p@h/p.whl"
async def test_an_agent_json_that_does_not_parse_refuses_the_export(demo)
async def test_the_facts_warn_when_another_wocai_cannot_import_it(demo, monkeypatch)
async def test_too_little_free_space_refuses_with_export_no_space(demo, monkeypatch)
async def test_the_snapshot_never_suspends_inside_the_project_lock(demo):
    task = asyncio.ensure_future(store.export_snapshot("demo", KeyScanner([]), app_version="0.1.0"))
    await asyncio.sleep(0)
    assert task.done()                       # I2: one loop step, no await inside
async def test_a_write_that_comes_after_the_snapshot_is_not_in_it(demo):
    snap, _ = await asyncio.gather(store.export_snapshot(...), store.apply(WriteFile(project="demo", path="files/a.txt", text="new"), USER))
    assert ZipFile(...).read("demo/files/a.txt") == b"old"
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_export_snapshot.py -q`. Expect: fail.
- [ ] Implement. Then run the whole backend suite, because `write_canvas` and the agent.json write now use the new functions: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`.
- [ ] Commit: `git add backend/wocai/store/export.py backend/wocai/store/canvas.py backend/wocai/store/commands/agents.py backend/wocai/store/store.py backend/tests/test_export_snapshot.py` — message: `Pass 5 T4: the export zip, written under the project lock with the key scan and null pins (M3, I2)`.

## Task 5 — The export API: two steps, tickets, busy checks, sweep (M2, L2, D6)

**Files**
- Create `backend/wocai/api/transfer.py` (the export part).
- Modify `backend/wocai/api/__init__.py` (include `transfer.router`).
- Modify `backend/wocai/api/deps.py` (`get_exports`).
- Modify `backend/wocai/api/projects.py` (lines 47–66).
- Modify `backend/wocai/settings.py` (`exports_root`).
- Modify `backend/wocai/main.py` (codes at lines 52–100; the store at line 140 gets `exports_root=settings.exports_root`; `app.state.exports`; `store.exports.sweep()` in the lifespan before `watcher.reconcile_all()`, lines 248–256).
- Modify `backend/openapi.json` and `frontend/src/api/generated.ts`.
- Test `backend/tests/test_export_api.py`.

**Interfaces**
- `Settings.exports_root: Path` comes from `WOCAI_EXPORTS_ROOT`, default `/tmp/wocai-exports`.
- `_refuse_during_sync(environments, project_id, *, action: str)` and `_refuse_during_turn(assistant, project_id, *, action: str)`. The message is f"… {action} when the sync has ended." Rename and delete pass `action="Rename or delete it"`. Export passes `action="Export it"`.
- In `transfer.py`:
  - `EXPORT_TOKEN_TTL_S = 600`, `EXPORTS_PER_APP = 2`.
  - `class ExportTickets`:
    - `__init__(self, area: ExportArea, *, ttl_s: float = EXPORT_TOKEN_TTL_S, clock: Callable[[], float] = time.monotonic)`.
    - `reserve(project: str, author: str) -> None`. A pending ticket of the same project is discarded, so a new export replaces it. A ticket of that project that streams now raises `export_busy`. Two tickets in the app (reserved, pending or streaming) raise `export_busy`.
    - `release(project: str) -> None`.
    - `issue(project: str, author: str, name: str) -> tuple[str, str]` gives the token and the ISO UTC expiry. It schedules `loop.call_later(ttl_s, self.purge)`.
    - `take(token: str, author: str) -> tuple[str, str]` gives the file name and the project. It is single use. An unknown, used, expired or foreign token raises `PathError("not_found", "This download is not available. Export the project again.")`.
    - `finish(token: str) -> None` removes the file and the ticket.
    - `discard(token: str, author: str) -> None`.
    - `purge() -> None` removes expired pending tickets and their files.
  - `class ProjectExportView(BaseModel)`: `token`, `file_name` (`"<id>.zip"`), `expires_at`, `zip_bytes`, `content_bytes`, `files`, `left_out`, `importable`, `warnings`.
  - `POST /projects/{project_id}/export -> ProjectExportView`. The steps: `store.project_root`; `runs.busy` gives `run_in_progress` "Run {x} is in progress. Export the project when the run has ended."; `_refuse_during_sync(action="Export it")`; `_refuse_during_turn(action="Export it")`; `config.key_scanner()` (a `PathError` becomes `export_refused` "The model settings cannot be read, so the export cannot check the files for keys. Correct the models in Settings, then export."); `reserve`; `store.export_snapshot(..., app_version=request.app.version)` (`release` on any error); `issue`.
  - `GET /exports/{token}`, with `response_class=Response` and `responses={200: {"content": {"application/zip": {}}}}`. A token that does not match `^[0-9a-f]{32}$` gives 404. `Sec-Fetch-Site: cross-site`, or an `Origin` that fails `origin_allowed`, gives `forbidden_origin` 403, and the ticket is not taken. Then `take`. The response is `_OneShotDownload(StreamingResponse)`, whose `__call__` wraps `super().__call__` in `try/finally: tickets.finish(token)`. It streams a sync generator of 64 KiB blocks from `store.exports.open(name)`. Headers: `Content-Type: application/zip`, `Content-Disposition: attachment; filename="<id>.zip"`, `Content-Length`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`.
  - `DELETE /exports/{token}` gives 204.
- Codes: `export_refused` 409, `export_busy` 409, `export_no_space` 507.

- [ ] Write the failing tests (an app fixture in the style of `test_project_lifecycle.py`, plus `monkeypatch.setenv("WOCAI_EXPORTS_ROOT", str(tmp_path / "exports"))`):
```python
async def test_an_export_gives_the_facts_and_a_token_of_128_bits(client)   # re.fullmatch(r"[0-9a-f]{32}", token); file_name == "demo.zip"
async def test_the_download_streams_once_then_the_file_is_gone(client, tmp_path):
    r = await client.get(f"/api/exports/{token}")
    assert r.headers["content-type"] == "application/zip"
    assert r.headers["content-disposition"] == 'attachment; filename="demo.zip"'
    ZipFile(io.BytesIO(r.content)).testzip()
    assert list((tmp_path / "exports").iterdir()) == []
    assert (await client.get(f"/api/exports/{token}")).status_code == 404
async def test_a_cross_site_download_is_refused_and_the_ticket_stays(client)     # 403 forbidden_origin, then 200
async def test_a_token_of_another_author_is_not_found(app, client)            # dependency_overrides[current_author]
async def test_an_export_is_refused_during_a_sync(client, app)                # 409 environment_busy, "Export it when the sync has ended"
async def test_an_export_is_refused_during_a_run(client, app, monkeypatch)    # runs.busy -> "x/r1"; 409 run_in_progress
async def test_an_export_is_refused_during_an_assistant_turn(client, app, monkeypatch)  # 409 turn_in_progress
async def test_a_second_export_of_a_project_replaces_the_first(client, tmp_path)  # first token 404; one file
async def test_a_third_export_in_the_app_is_refused(client)                   # projects a, b, c -> 409 export_busy
async def test_a_cancelled_export_frees_its_slot(client)                      # DELETE 204; a third export now works
async def test_an_expired_token_is_gone_and_its_file_removed(app, client, monkeypatch)  # move the clock 601 s; purge()
async def test_a_dropped_download_removes_the_file(app, tmp_path):
    # Call the app as ASGI: receive -> {"type": "http.disconnect"}; send raises OSError after
    # http.response.start. The exports folder is then empty.
def test_the_startup_sweep_removes_files_that_a_crash_left(app, tmp_path):
    (tmp_path / "exports").mkdir(); (tmp_path / "exports" / "export-old.zip").write_bytes(b"x")
    with TestClient(app): pass
    assert list((tmp_path / "exports").iterdir()) == []
async def test_a_foreign_origin_cannot_start_an_export(client)                # 403
async def test_the_zip_holds_no_author_id(app, client):
    app.dependency_overrides[current_author] = lambda: Author(kind="user", id="zz-author-7f3a")
    ...; assert b"zz-author-7f3a" not in body
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_export_api.py -q`. Expect: fail.
- [ ] Implement. Update the rename and delete callers of the two helpers. Then regenerate the schema: `docker compose -f docker-compose.dev.yml run --rm backend python -m wocai.api.schema > backend/openapi.json` and `cd frontend && npm run gen:api`.
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_export_api.py tests/test_project_lifecycle.py tests/test_openapi_dump.py -q` and `cd frontend && npx vitest run src/api/generated.test.ts`. Expect: pass.
- [ ] Commit: `git add backend/wocai/api/transfer.py backend/wocai/api/__init__.py backend/wocai/api/deps.py backend/wocai/api/projects.py backend/wocai/settings.py backend/wocai/main.py backend/openapi.json frontend/src/api/generated.ts backend/tests/test_export_api.py` — message: `Pass 5 T5: export in two steps with a single-use token, busy refusals and the temp sweep (M2, L2)`.

## Task 6 — The zip directory first (M1)

**Files**
- Create `backend/wocai/store/zip_directory.py`.
- Create `backend/tests/zip_helpers.py`.
- Test `backend/tests/test_zip_directory.py`.

**Interfaces**
- `class ZipDirectory(NamedTuple)`: `entries: int`, `size: int`, `offset: int`.
- `read_zip_directory(handle: BinaryIO) -> ZipDirectory`. It finds the end-of-central-directory record in the last 65,557 bytes, and follows the zip64 locator and record when a field is `0xFFFF` or `0xFFFFFFFF`. It raises `PathError("import_refused", …)` for: no record ("This file is not a Wocai export: it is not a zip file."); disk numbers not 0, or entries on this disk not equal to the total ("a spanned archive"); more than `ZIP_MAX_ENTRIES` entries; a directory over `ZIP_MAX_DIRECTORY_BYTES`. It returns the handle to position 0.
- `zip_helpers`:
  - `ZipSpec(name: str, data: bytes = b"", mode: int = 0o100644, flag_bits: int = 0, method: int = ZIP_DEFLATED)`.
  - `make_zip(specs: list[ZipSpec], *, manifest: dict | None = DEFAULT_MANIFEST) -> bytes`.
  - `patch_bytes(data: bytes, old: bytes, new: bytes) -> bytes` (the same length; every place).
  - `with_eocd(data: bytes, *, entries: int | None = None, size: int | None = None, disk: int | None = None, zip64: bool = False) -> bytes`.

- [ ] Write the failing tests:
```python
def test_the_directory_of_an_ordinary_zip_is_read():
    assert read_zip_directory(io.BytesIO(make_zip([ZipSpec("demo/canvas.json", b"{}")]))).entries == 2
def test_more_than_10000_entries_are_refused_before_the_zip_is_opened()   # with_eocd(entries=10_001)
def test_a_directory_over_8_mib_is_refused()                             # with_eocd(size=8_388_609)
def test_a_spanned_archive_is_refused()                                  # with_eocd(disk=1)
def test_the_zip64_record_is_read_and_its_count_checked()                # with_eocd(zip64=True, entries=10_001)
def test_a_file_that_is_not_a_zip_is_refused():
    with pytest.raises(PathError) as exc: read_zip_directory(io.BytesIO(b"hello"))
    assert exc.value.code == "import_refused" and "not a zip file" in exc.value.message
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_zip_directory.py -q`. Expect: fail.
- [ ] Implement.
- [ ] Run again. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/zip_directory.py backend/tests/zip_helpers.py backend/tests/test_zip_directory.py` — message: `Pass 5 T6: read the zip directory before the zip is opened (M1)`.

## Task 7 — The import plan: names, types, allow-list, manifest, content, limits (M4, L3, L4, L6)

**Files**
- Create `backend/wocai/store/project_import.py` (the plan part).
- Modify `backend/wocai/store/commands/files.py` (`ImportCaps`, lines 123–155).
- Test `backend/tests/test_import_plan.py`.

**Interfaces**
- `ImportCaps.__init__(self, *, max_files: int | None = None)`. None reads `IMPORT_MAX_FILES` at check time. The existing callers do not change.
- `forbid_unknown(model: type[BaseModel], data: object, where: str = "") -> str | None` gives the dotted place of the first key that the model, or a nested model in a field (`X | None`, `list[X]`), does not declare. I found no pydantic per-call `extra` override, so this walker stands in for `extra="forbid"` on `Canvas` and `AgentSettings`.
- `class ImportEntry(NamedTuple)`: `info: zipfile.ZipInfo`, `relpath: str`, `kind: Literal["file", "dir"]`.
- `class ImportPlan(NamedTuple)`: `manifest: ExportManifest`, `entries: list[ImportEntry]`, `agents: dict[str, str | None]` (slug to the model label), `checked: dict[str, bytes]` (the bytes of `canvas.json`, each `agent.json` and the requirements files, already read and checked).
- `plan_import(zf: zipfile.ZipFile) -> ImportPlan`. It raises `import_refused`, `import_too_large` or `import_too_many` with one message for the first problem.
  - **The manifest:** a root file entry `wocai-export.json`, at most `MANIFEST_MAX_BYTES`, read with a cap. It is checked in this order: JSON, then `format == "wocai-project"` (else "This file is not a Wocai export."), then `version == 1` (else f"This export has format version {v}. This Wocai reads version 1 only."), then `ExportManifest.model_validate` (extra forbidden), then `project` equal to the one root folder name, which passes `validate_project_id`.
  - **Names** (each entry, through `printable_cut`): use `orig_filename`; refuse NUL, or `orig_filename != filename`; UTF-8 only with flag bit 11 (0x800), else `isascii()`; refuse "/" at the start, a backslash, or a drive letter (`^[A-Za-z]:`); every name not the manifest must be under `<root>/`; each segment must pass `segment_refusal`; the path must pass `path_refusal`; refuse duplicates after NFC and case folding (folders included); refuse a path that is a file in one entry and a folder (or an implied parent) in another; refuse a folder entry with `file_size` or `compress_size` not 0.
  - **The allow-list:** `app_part` for each entry and for each implied parent folder. A case variant is refused.
  - **Types (L3):** `mode = external_attr >> 16`; refuse a mode other than 0 that is not `S_ISREG` or `S_ISDIR`; refuse a mode that does not agree with the trailing "/"; refuse `flag_bits & 0x1` (encrypted); refuse a `compress_type` other than `ZIP_STORED` or `ZIP_DEFLATED`.
  - **Directory limits:** more than `PROJECT_IMPORT_MAX_FILES` files; a `file_size` over `IMPORT_FILE_MAX_BYTES`; a sum over `IMPORT_TOTAL_MAX_BYTES`.
  - **Content (L6):** `canvas.json` is required. It must parse as JSON (at most `PARSED_FILE_MAX_BYTES`), give no `forbid_unknown(Canvas, …)` hit, and pass `Canvas.model_validate`. Each `agent.json` likewise with `AgentSettings`, and any `pin` not null is refused ("a pinned Output; an export writes every pin as null"). Requirements files must be at most `REQUIREMENTS_MAX_BYTES` and UTF-8.

- [ ] Write the failing tests (`plan = plan_import(ZipFile(io.BytesIO(make_zip(...))))`):
```python
def test_an_export_of_the_app_plans_cleanly(exported_demo_zip)       # from Task 4: plan.agents == {"x": None}
def test_no_manifest_is_not_a_wocai_export()
def test_another_format_is_not_a_wocai_export()
def test_an_unknown_format_version_is_refused():                       # version 2 -> "format version 2" in message
def test_an_unknown_manifest_field_is_refused()                        # "author": "x"
def test_a_manifest_over_64_kib_is_refused()
def test_the_manifest_must_name_the_one_root_folder()
def test_two_root_folders_are_refused()
@pytest.mark.parametrize("name", ["/demo/files/a", "demo/../x", "demo\\files\\a", "demo/files/C:x",
    "demo/files/\x7f.txt", "demo/files/.env", "demo/files/__pycache__/a.pyc", "demo/files/a.tmp",
    "demo/files/CON.txt", "demo/" + "a/" * 32 + "f", "demo/files/" + "a" * 1_020])
def test_a_refused_name_stops_the_import(name)                         # code import_refused
def test_a_nul_in_a_name_is_refused()                                  # patch_bytes after make_zip
def test_a_non_ascii_name_without_the_utf8_flag_is_refused()
def test_names_equal_after_folding_are_refused()                       # demo/files/A.txt + demo/files/a.txt
def test_a_path_that_is_a_file_and_a_folder_is_refused()               # demo/files/a + demo/files/a/b
def test_a_folder_entry_with_data_is_refused()
@pytest.mark.parametrize("name", ["demo/notes.txt", "demo/history/log.jsonl", "demo/assistant/memory.md",
    "demo/agents/x/runs/r/out.md", "demo/environment/logs/l.log", "demo/environment/extra.txt",
    "demo/agents/x/extra.txt", "demo/Canvas.json", "demo/agents/x/soul.md/y"])
def test_an_entry_an_export_cannot_hold_is_refused(name)
@pytest.mark.parametrize("mode", [0o120777, 0o010644, 0o060644])         # link, FIFO, device
def test_a_link_or_a_special_entry_is_refused(mode)
def test_an_encrypted_entry_is_refused()                               # flag_bits=0x1
def test_a_method_other_than_stored_or_deflate_is_refused()            # ZIP_BZIP2
def test_the_directory_limits_stop_the_import(monkeypatch)             # IMPORT_FILE_MAX_BYTES=4 -> import_too_large; PROJECT_IMPORT_MAX_FILES=1 -> import_too_many
def test_an_unknown_field_in_canvas_json_is_refused()                  # message names "canvas.json" and "extra"
def test_an_unknown_field_in_an_output_entry_is_refused()              # "outputs.0.colour"
def test_a_pin_that_is_not_null_is_refused()
def test_a_requirements_file_over_256_kib_or_not_utf8_is_refused()
def test_a_missing_canvas_json_is_refused()
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_import_plan.py -q`. Expect: fail.
- [ ] Implement. Read the limits through their modules so a test can monkeypatch them.
- [ ] Run again, then `tests/test_import.py`, because `ImportCaps` changed. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/project_import.py backend/wocai/store/commands/files.py backend/tests/test_import_plan.py` — message: `Pass 5 T7: the import plan refuses every entry an export cannot hold (M4, L3, L4, L6)`.

## Task 8 — The import writer: staging, confined writes, mirror, final move (H1, H2, L1, L3, I1, I5)

**Files**
- Modify `backend/wocai/store/project_import.py` (add `stage_import`, `ImportedAgent`, `ImportResult`).
- Modify `backend/wocai/store/confined.py` (after line 482).
- Modify `backend/wocai/store/commands/files.py` (add `ImportProject`, `_import_project`, `numbered_project_id`, and the registration next to lines 110–112).
- Modify `backend/wocai/store/commands/__init__.py`.
- Modify `backend/wocai/store/store.py` (the `apply` project branch at lines 1756–1770; new methods).
- Test `backend/tests/test_project_import.py`.

**Interfaces**
- `confined.create_file(root: Path, relpath: str) -> ContextManager[BinaryIO]`: `O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC` in the verified parent, then `os.fchmod(fd, 0o644)`. It never replaces anything.
- `confined.make_folder(root: Path, relpath: str) -> None`: `mkdir` relative to the verified parent, then open it `O_DIRECTORY|O_NOFOLLOW` and `os.fchmod(fd, 0o755)`. `FileExistsError` when anything is at the name.
- `stage_import(staging: Path, zf: zipfile.ZipFile, plan: ImportPlan, *, mirror_cap: int, cancelled: threading.Event) -> None`. It makes folders with `make_folder` (entries and implied parents). It streams each file in 64 KiB blocks from `zf.open(info)` to `create_file`, counted with `ImportCaps(max_files=transfer_format.PROJECT_IMPORT_MAX_FILES)`, and reads to the end so the CRC is checked. A `BadZipFile` becomes `import_refused` "… is damaged". Bytes read not equal to `file_size` become `import_refused`. It checks `cancelled.is_set()` for each block.
  - It writes the bytes in `plan.checked` for those paths. **`requirements.txt` loses its first line when that line matches `_PINS_HEAD` (H1).**
  - Then it makes `history/` and `agents/<a>/runs/`, and `files/`, `agents/`, `environment/` when they are missing.
  - Then it builds `Mirror(staging, BlobStore(staging), mirror_cap)`, calls `refresh` for each written path where `on_surface(rel)`, then `save()` (I1). No `log.jsonl` is written.
- `class ImportedAgent(BaseModel)`: `agent: str`, `model: str | None`. `class ImportResult(BaseModel)`: `project_id: str`, `agents: list[ImportedAgent]` (sorted by agent).
- `numbered_project_id(base: str, n: int) -> str` = `base[: MAX_PROJECT_ID_LENGTH - len(f"-{n}")].rstrip("-") + f"-{n}"`.
- `class ImportProject(Command)`: `staging: str = Field(pattern=r"^[0-9a-f]{32}$")`, `name: str`; `locked_projects() -> (slugify(self.name),)`.
- `_import_project(projects_root: Path, cmd: ImportProject) -> CommandResult`. It is one synchronous step (L1). The id is the first free one of `slugify(name)`, `-2`, `-3`, …, checked with `os.stat(id, dir_fd=root_fd, follow_symlinks=False)`. Then `os.rename(cmd.staging, id, src_dir_fd=staging_fd, dst_dir_fd=root_fd)`. Both descriptors are opened `O_DIRECTORY|O_NOFOLLOW`. It returns `CommandResult(project_id=id)`. A comment says that only the base slug is locked, and that this is safe because the handler is synchronous. Phase 10: the root is `apply`'s `projects_root`, and nothing else.
- `ProjectStore`:
  - `async def import_project(self, upload: BinaryIO, author: Author) -> ImportResult`. When `self._importing` is set, it raises `PathError("import_busy", "Another project import is running. Import this file when it has ended.")`.
  - It runs `self._stage` with `asyncio.to_thread` under `asyncio.shield`. If the coroutine is cancelled, it sets `cancelled`, and a done callback removes a staging folder that succeeded and clears `_importing`.
  - Then `await self.apply(ImportProject(staging=name, name=plan.manifest.project), author)`. Then `finally`: `_remove_staging(name)` (a no-op after the move) and `_importing = False`.
  - `_stage(self, upload: BinaryIO, cancelled: threading.Event) -> tuple[str, ImportPlan]`: `read_zip_directory`, then `ZipFile` (`BadZipFile`, `LargeZipFile`, `NotImplementedError` and `RuntimeError` become `import_refused`), then `plan_import`, then `_new_staging`, then `stage_import`. It removes its own staging folder on any error.
  - `_new_staging(self) -> tuple[str, Path]`: `os.mkdir(projects_root/STAGING_DIR, 0o755)` with `FileExistsError` ignored. `confined.folder_exists`, else `PathError("path_outside_project", ".wocai-staging is not a folder. Remove it in VS Code.")`. Then an exclusive `mkdir(secrets.token_hex(16), dir_fd=…)` with `fchmod 0o755`.
  - `_remove_staging(self, name: str) -> None`: `shutil.rmtree(name, dir_fd=staging_fd)`; a missing folder is fine.
  - `sweep_staging(self) -> int`.
  - In `apply`'s project branch: `if isinstance(cmd, ImportProject): self.forget_history(project_id)`.

- [ ] Write the failing tests:
```python
async def test_an_export_imports_as_a_new_project_with_the_same_files(store, demo_zip):
    result = await store.import_project(io.BytesIO(demo_zip), USER)
    assert result.project_id == "demo-2"           # "demo" exists
    # every file of the app's parts has equal bytes; agent.json pins null; requirements.txt without its header

async def test_every_export_of_an_odd_but_valid_project_imports(store)
    # Review Focus 1: unicode names, nested workspace, empty folders, a pinned Output, an unknown
    # field in agent.json, a DEL name and files/.env (left out) -> export (Task 4) -> import works
async def test_the_id_gets_the_next_free_number(store)                 # demo, demo-2 exist -> demo-3
async def test_a_long_id_keeps_the_limit_with_its_number(store)        # len <= 250, endswith "-2"
async def test_the_new_project_has_an_empty_history_and_no_chat_or_runs(store):
    assert store.history_status(pid).undo is None
    assert not (root / "assistant").exists() and list((root / "agents/x/runs").iterdir()) == []
async def test_files_get_0644_and_folders_0755_whatever_the_zip_says(store)    # zip modes 0o100777 / 0o40700
async def test_a_damaged_entry_leaves_no_project_and_no_staging_folder(store)  # CRC patched
async def test_an_entry_larger_than_its_directory_says_is_refused_while_written(store)
async def test_the_import_makes_no_watcher_entry_live_or_at_startup(store):
    # Review Focus 4: ProjectWatcher(...).reconcile_all() and _reconcile(pid, every imported path, watcher author)
    assert store.history_status(pid).undo is None
async def test_an_imported_requirements_txt_header_is_not_trusted(store):
    assert not (root / "environment/requirements.txt").read_text().startswith(PINS_HEADER)
    assert store.read_environment(pid).txt_in_sha256 is None
async def test_a_second_import_while_one_runs_is_refused(store)        # a blocking upload object -> import_busy
async def test_a_cancelled_import_stops_its_thread_and_leaves_no_staging_folder(store)  # Review Focus 2
    # cancel task 1; release the upload; wait; .wocai-staging is empty; no new project; a next import works
async def test_the_staging_folder_is_never_a_project_during_an_import(store)
async def test_a_link_at_the_staging_folder_refuses_the_import(store, tmp_path)  # target folder stays empty
async def test_the_sweep_removes_a_staging_folder_that_a_crash_left(store)
async def test_a_nested_zip_is_written_as_one_file(store)
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_project_import.py -q`. Expect: fail.
- [ ] Implement.
- [ ] Run again, then the full suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/project_import.py backend/wocai/store/confined.py backend/wocai/store/commands/files.py backend/wocai/store/commands/__init__.py backend/wocai/store/store.py backend/tests/test_project_import.py` — message: `Pass 5 T8: an import writes a hidden staging folder and moves it to a new id in one step (H1, H2, L1, I1)`.

## Task 9 — The import route, the size guard, no Sync (L5, I6, M5 answer, H1)

**Files**
- Modify `backend/wocai/api/transfer.py` (the import route).
- Modify `backend/wocai/api/guard.py` (lines 82–132).
- Modify `backend/wocai/main.py` (codes; the guard at lines 295–300; `store.sweep_staging()` in the lifespan before `reconcile_all`).
- Modify `backend/openapi.json` and `frontend/src/api/generated.ts`.
- Test `backend/tests/test_import_api.py` and `backend/tests/test_request_size.py`.

**Interfaces**
- `guard._PROJECT_IMPORT_ROUTE = re.compile(r"/api/project-imports")` (`fullmatch`, POST only).
- `RequestSizeGuard(app, *, upload_limit: int, project_import_limit: int, other_limit: int, refuse)`. `limit_for` checks the import route first. Update the existing tests.
- `main.py` passes `project_import_limit=file_commands.IMPORT_TOTAL_MAX_BYTES + transfer_format.ZIP_MARGIN_BYTES`.
- `class ImportedAgentView(BaseModel)`: `agent: str`, `model: str | None`, `configured: bool`. `class ProjectImportView(BaseModel)`: `id: str`, `agents: list[ImportedAgentView]`.
- `POST /project-imports` with `upload: UploadFile = File(...)` (Starlette spools it to a temp file) gives `ProjectImportView`. The steps: `store.import_project(upload.file, author)`; then `await environments.forget(store.project_root(id))` (I6); the labels come from `config.list_models()`, and a `PathError` there means no labels. It starts **no** Sync.
- Codes: `import_refused` 400, `import_busy` 409.

- [ ] Write the failing tests:
```python
async def test_an_import_answers_the_new_id_and_each_agents_model(client, app):
    # config model "glm"; agents x (glm), y ("gone"), z (None)
    assert r.json() == {"id": "demo", "agents": [
        {"agent": "x", "model": "glm", "configured": True},
        {"agent": "y", "model": "gone", "configured": False},
        {"agent": "z", "model": None, "configured": False}]}
async def test_an_import_starts_no_sync(client, app):
    assert app.state.environments.live_mode("demo") is None
    assert (await client.get("/api/projects/demo/environment")).json()["state"] == "stale"
async def test_an_imported_requirements_txt_reads_stale_and_a_run_start_refuses(client, app)  # Review Focus 3
    # header that matches requirements.in; agent with model "glm"; POST run -> 409 environment_not_ready
async def test_an_import_removes_a_venv_left_at_its_path(client, app, script_worker)
    # create "demo", wait_idle, venv exists; shutil.rmtree(the project folder) by hand; import "demo"; venv gone
async def test_a_refused_zip_is_400_import_refused_with_the_first_problem(client)
async def test_a_foreign_origin_cannot_import(client)                  # 403 forbidden_origin
def test_the_startup_sweep_removes_a_staging_folder(app, tmp_path)     # TestClient lifespan

# test_request_size.py
async def test_the_project_import_route_has_its_own_limit():
    guard = RequestSizeGuard(inner, upload_limit=100, project_import_limit=50, other_limit=10, refuse=refuse)
    # POST /api/project-imports 51 B -> 413; 50 B -> 200; POST /api/project-imports/x -> other limit
async def test_a_large_project_import_is_refused_before_a_temp_file_is_made(app):
    # IMPORT_TOTAL_MAX_BYTES=8 -> limit 8_388_616; a body of 9 MiB -> 413, "8388616 bytes" in message, no new temp file
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_import_api.py tests/test_request_size.py -q`. Expect: fail.
- [ ] Implement. Then regenerate the schema: `docker compose -f docker-compose.dev.yml run --rm backend python -m wocai.api.schema > backend/openapi.json` and `cd frontend && npm run gen:api`.
- [ ] Run again, plus `tests/test_openapi_dump.py` and `cd frontend && npx vitest run src/api/generated.test.ts`. Expect: pass.
- [ ] Commit: `git add backend/wocai/api/transfer.py backend/wocai/api/guard.py backend/wocai/main.py backend/openapi.json frontend/src/api/generated.ts backend/tests/test_import_api.py backend/tests/test_request_size.py` — message: `Pass 5 T9: POST /api/project-imports with its own body limit; no Sync; the old venv forgotten (L5, I6, H1)`.

## Task 10 — Frontend: Export project in the picker row and the canvas toolbar

**Files**
- Modify `frontend/src/api/types.ts` and `frontend/src/api/client.ts` (lines 156–162).
- Create `frontend/src/projects/transferText.ts` (+ test) and `frontend/src/projects/ExportProject.tsx` (+ test).
- Modify `frontend/src/projects/ProjectPicker.tsx` (`rowActions`, lines 77–86) and its test.
- Modify `frontend/src/App.tsx` (toolbar, lines 252–255) and `App.test.tsx`.
- Modify `frontend/src/app.css`.
- Read first: `.docs/design-system/components/Dialog.md`, `Toolbar.md`, `ProjectPicker.md`, `IconButton.md`. Do not edit them.

**Interfaces**
- Types: `ProjectExportView = components['schemas']['ProjectExportView']`.
- `api.exportProject(id: string): Promise<ProjectExportView>` (POST `/api/projects/{id}/export`); `api.exportUrl(token: string): string` (`/api/exports/{token}`); `api.discardExport(token: string): Promise<void>` (DELETE).
- `leftOutNote(count: number): string | null`. Exact text: `1 name is left out: a name that starts with a dot, a __pycache__ folder, a temp file, a link or a name the app cannot use.` and `{n} names are left out: names that start with a dot, __pycache__ folders, temp files, links and names the app cannot use.`
- `exportFactsLines(view: ProjectExportView): string[]` gives `Size: {formatSize(zip_bytes)} ({files} files, {formatSize(content_bytes)} before compression)`, then the left-out note, then each warning.
- `ExportProjectButton({ projectId, variant }: { projectId: string; variant: 'row' | 'toolbar' })` uses the lucide `Download` icon, `aria-label` "Export {id}" in a row and "Export project" in the toolbar.
- The dialog shows "Preparing the export…" while the POST runs. Then it shows the lines, or the refusal message inline with only Close. Download is `<a href={api.exportUrl(token)} download={file_name}>`; a click closes the dialog. Cancel or Escape calls `discardExport`.

- [ ] Write the failing tests:
```ts
// transferText.test.ts
it('says how many names are left out', () => {
  expect(leftOutNote(0)).toBeNull()
  expect(leftOutNote(3)).toBe('3 names are left out: names that start with a dot, __pycache__ folders, temp files, links and names the app cannot use.')
})
// ExportProject.test.tsx
it('shows the size, the left-out names and a warning before the download')
it('shows a refusal inline and offers no Download')       // ApiError 409 export_refused "files/notes.md holds a configured API key…"
it('downloads from the token URL with the project file name')  // href "/api/exports/<token>", download "demo.zip"
it('Cancel and Escape give the slot back')                // discardExport called once with the token
// ProjectPicker.test.tsx
it('each project row has Export project')                 // getByRole('button', { name: 'Export alpha' })
// App.test.tsx
it('the canvas toolbar has Export project')
```
- [ ] Run: `cd frontend && npx vitest run src/projects/transferText.test.ts src/projects/ExportProject.test.tsx src/projects/ProjectPicker.test.tsx src/App.test.tsx`. Expect: fail.
- [ ] Implement with the `wc-dialog wc-float` classes, as `FileImport.tsx` uses them, and `onDialogKeyDown`.
- [ ] Run again, then `cd frontend && npm test`. Expect: pass.
- [ ] Commit: `git add frontend/src/api/types.ts frontend/src/api/client.ts frontend/src/projects/transferText.ts frontend/src/projects/transferText.test.ts frontend/src/projects/ExportProject.tsx frontend/src/projects/ExportProject.test.tsx frontend/src/projects/ProjectPicker.tsx frontend/src/projects/ProjectPicker.test.tsx frontend/src/App.tsx frontend/src/App.test.tsx frontend/src/app.css` — message: `Pass 5 T10: Export project in the picker and the toolbar, with the facts before the download`.

## Task 11 — Frontend: Import project… with the sender sentence, the script count and the result toast (M5)

**Files**
- Create `frontend/src/projects/zipDirectory.ts` (+ test) and `frontend/src/projects/ImportProject.tsx` (+ test).
- Modify `frontend/src/projects/transferText.ts` (+ test), `frontend/src/api/types.ts`, `frontend/src/api/client.ts`, `frontend/src/projects/ProjectPicker.tsx` (the create form, lines 107–124) and its test, and `frontend/src/app.css`.

**Interfaces**
- Types: `ProjectImportView`, `ImportedAgentView`.
- `api.importProject(file: File): Promise<ProjectImportView>` sends a `FormData` field `upload` to POST `/api/project-imports`.
- `PROJECT_IMPORT_BODY_MAX = 276_824_064`. It is a copy of the server value, like `RANGE_MAX_BYTES`.
- `readZipNames(blob: Blob): Promise<string[] | null>`. It reads the last `min(size, 65_557)` bytes, the end-of-central-directory record (and zip64), then the central directory. It gives null for "not a zip", more than 10,000 entries, or a directory over 8 MiB. A name is decoded as UTF-8 when flag bit 11 is set, else as ASCII.
- `countScripts(names: string[]): number` counts the file names under the root folder that end with `.py` (case-insensitive). The manifest does not count.
- `importedMessage(view: ProjectImportView): string`. Example: `Imported as "demo-2". extractor uses glm. writer: model "gpt" is not configured; choose a model in its settings. reviewer: no model is chosen.`
- `ImportProjectButton({ onImported }: { onImported: (id: string) => void })` shows "Import project…" with the lucide `Upload` icon and a hidden `<input type="file" accept=".zip,application/zip" data-testid="project-import-input">`.
- The dialog sentence (exact): `An imported project is code from its sender. When it runs, its scripts can read and change your other projects and reach the internet. This file holds {n} scripts. Import it only from a person you trust.` ("1 script" for one). When the count is null: `Wocai could not count the scripts in this file.` A file over the body limit shows `This file is larger than 264 MiB. Wocai cannot import it.` and no Import button.
- On success: an info toast with `importedMessage`, then `load()` of the projects, then `onOpen(view.id)`. An error shows inline in the dialog.

- [ ] Write the failing tests:
```ts
// zipDirectory.test.ts — a small stored-zip writer in the test file builds the input
it('reads the names of a zip', async () => { expect(await readZipNames(storedZip(['wocai-export.json', 'demo/a.py']))).toEqual([...]) })
it('decodes UTF-8 names when the flag is set')
it('gives null for a file that is not a zip')
it('gives null for more than 10,000 entries')             // patched count
it('counts the .py files under the root folder only', () => {
  expect(countScripts(['wocai-export.json', 'demo/agents/x/workflow/10-a/scripts/run.PY', 'demo/files/a.txt', 'demo/x/'])).toBe(1)
})
// transferText.test.ts
it('names the new project and each agent model')
// ImportProject.test.tsx
it('says the file is code from its sender and how many scripts it holds')
it('imports, toasts the models and opens the new project')
it('refuses a file over the body limit before the upload')
it('shows a refusal of the server inline')
// ProjectPicker.test.tsx
it('has Import project…')
```
- [ ] Run: `cd frontend && npx vitest run src/projects/zipDirectory.test.ts src/projects/ImportProject.test.tsx src/projects/transferText.test.ts src/projects/ProjectPicker.test.tsx`. Expect: fail.
- [ ] Implement. Pass `onOpen` from `ProjectPicker` to `ImportProjectButton`.
- [ ] Run again, then `cd frontend && npm test`. Expect: pass.
- [ ] Commit: `git add frontend/src/projects/zipDirectory.ts frontend/src/projects/zipDirectory.test.ts frontend/src/projects/ImportProject.tsx frontend/src/projects/ImportProject.test.tsx frontend/src/projects/transferText.ts frontend/src/projects/transferText.test.ts frontend/src/projects/ProjectPicker.tsx frontend/src/projects/ProjectPicker.test.tsx frontend/src/api/types.ts frontend/src/api/client.ts frontend/src/app.css` — message: `Pass 5 T11: Import project… says the project is code from its sender and counts its scripts (M5)`.

## Task 12 — E2E: export a project, import it, the new project needs a Sync

**Files**
- Create `frontend/e2e/project-transfer.spec.ts`.

**Interfaces**
- Consumes `BACKEND` from `e2e/helpers.ts` and the e2e model `e2e-fake`. The Environment tab is `.dv-tab` with the text "Environment", as in `happy-path.spec.ts`.

- [ ] Write the test:
```ts
test('export a project, import it, the new project opens and is not synced', async ({ page }) => {
  // page.request: POST /api/projects {name: 'share-me'}; an agent 'x' with model 'e2e-fake'; one script
  await page.goto('/')
  await page.getByRole('button', { name: 'Export share-me' }).click()
  await expect(page.getByText(/Size:/)).toBeVisible()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Download' }).click()])
  expect(download.suggestedFilename()).toBe('share-me.zip')
  const file = await download.path()
  // back on the picker: Import project…
  await page.getByTestId('project-import-input').setInputFiles(file)
  await expect(page.getByText('This file holds 1 script.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Import' }).click()
  await expect(page.getByText('Imported as "share-me-2"', { exact: false })).toBeVisible()
  await page.locator('.dv-tab', { hasText: 'Environment' }).click()
  await expect(page.getByText('Not synced')).toBeVisible()
})
```
- [ ] Run: `cd frontend && npm run e2e`. Expect: it fails before Tasks 10–11 are in. After them, it passes.
- [ ] Commit: `git add frontend/e2e/project-transfer.spec.ts` — message: `Pass 5 T12: the browser test of export and import`.

## Task 13 — Docs and housekeeping (D11, I3, I7)

**Files**
- Modify `.docs/architecture.md`:
  - Repository layout: the new modules.
  - "A project on disk": names that start with "." are the app's; `.wocai-staging/`.
  - Component map and data flow: the export and import paths.
  - "Errors": the new codes.
  - "Trust boundaries": the "project import" rails (I7). Also I3: the lock does not stop a script or a VS Code edit. Also the I2 decision and its cost.
  - "Testing strategy": the new test files.
- Modify `Wocai/USER-GUIDE.md`: a new section "Share or move a project" (D11), and a link to it from "Back up and move projects".
- Modify `.claude/CLAUDE.md` (status: Pass 5 built; the stack line names the new modules; "five Playwright specs").
- Modify `.docs/todo.md` and `.docs/todo_done.md` (TASK-083 done; CR-016 closed after the user reads the spec deltas below).

The USER-GUIDE section holds, in ASD-STE100: what an export holds and what it does not hold; that a move loses the history, the chat and the runs; the warning over 256 MiB; that an import makes a new project with no Sync; "an imported project is code from its sender: read `environment/requirements.in` and `requirements.txt`, then press Sync"; choose a model when a label is missing; that the backup is still the `tar` of the volume.

- [ ] Write the docs. Run `cd frontend && npm test` and `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` one last time.
- [ ] Commit: `git add .docs/architecture.md Wocai/USER-GUIDE.md .claude/CLAUDE.md .docs/todo.md .docs/todo_done.md` — message: `Pass 5 T13: docs for export and import; TASK-083 done`.

---

## Self-review

### Spec coverage

| SPEC point / rule | Task |
|---|---|
| §3 An export: manifest fields, one root folder, only the app's parts, left-out names, never history/assistant/runs/logs/config, pins null, source unchanged | 2, 4 |
| §3 A project id never starts with "." | 1 |
| §4 Picker: Import project…; row Export project; toolbar Export project | 10, 11 |
| §4 Export first shows size, left-out count, refusals; the warning over 256 MiB; then the download `<id>.zip` | 4, 5, 10 |
| §4 Import: one `.zip`; the sender sentence and the script count before it writes; a new project; `-2`, `-3`; empty history, no chat, no runs; each agent's model or missing label; no Sync | 8, 9, 11 |
| §4 canvas interactions: an imported project starts no Sync | 9 |
| §5 No Sync after an import; the pins header not trusted | 8 (header strip), 9 (no Sync, `stale`) |
| §5 Export refused (409) during a run, sync or turn; the message names it; one per project, two for the app | 5 |
| §11 Export reads through the store, follows no link, entries from bytes, never config/history/assistant/runs/logs/another project | 2, 4 |
| §11 Key search on bytes, inline and file keys; names the file, not the key; user-info URL | 3, 4 |
| §11 Two steps: Origin guard, busy check, snapshot under the lock, facts, 128-bit token, 10 min, author-bound, single GET, cross-site refused, `/tmp/wocai-exports/` 0600, deleted after download, on disconnect, at expiry, at startup; free-space refusal | 4, 5 |
| §11 Zip directory first: 10,000 entries, 8 MiB, spanned | 6 |
| §11 5,000 files, 100 MiB, 256 MiB, in the directory and while it writes; body limit cap + 8 MiB; temp file, not memory | 7, 8, 9 |
| §11 Name refusals (absolute, `..`, backslash, drive, NUL, control, encoding, name rule, ".", `__pycache__`, temp, 32 levels, 1,024 bytes, fold duplicates, file and folder); the exact allow-list; manifest valid, version 1, names the root | 7 |
| §11 Links, devices, encrypted, method, CRC, no nested extraction; modes 0644/0755; pin, unknown fields, requirements 256 KiB / UTF-8 | 7, 8 |
| §11 Staging through the store, random name, invisible to the list, API and watcher; one move under the lock; cleanup; startup sweep; one import at a time | 1, 8, 9 |
| §11 "Code from its sender"; known limits | 11, 13 |
| §12 Import errors: one error, the first problem, printable names; a missing model label is a note | 7, 9, 11 |
| §12 Export errors: names the key file or what is live | 4, 5 |
| §16 Portability path reworded | SPEC already done; 13 (docs) |
| H1 no automatic Sync, header not trusted | 8, 9 |
| H2 dot ids, staging, exclusive mkdir, confined writes, invisible | 1, 8 |
| H3 no link followed; the link tests | 2 |
| M1 | 6 |
| M2 | 5 |
| M3 | 3, 4 |
| M4 (import side) | 7 |
| M4 (export side: fold, depth, length) | 2 |
| M5 | 9 (answer), 11 (dialog), 13 (docs) |
| L1 | 8 |
| L2 | 4, 5 |
| L3 | 7, 8 |
| L4 | 7 |
| L5 | 9 |
| L6 | 7 |
| I1 mirror | 8 |
| I2 decision | Decisions, 4 (`test_the_snapshot_never_suspends_inside_the_project_lock`) |
| I3 doc | 13 |
| I4 dot names under `files/` counted | 2 |
| I5 store functions | 8 |
| I6 `forget(new_root)` | 9 |
| I7 rail name | 13 |
| Phase 10: root only from the store's projects root | 8 (`_import_project` uses `apply`'s root), 4/5 (`project_root`) |
| Phase 10: `-n` checks only that root | 8 |
| Phase 10: staging and export files global and swept | 5, 8, 9 |
| Phase 10: token bound to the author | 5 |
| Phase 10: no author id in the zip (test) | 5 |
| Phase 10: H1 before Phase 10 | 9 |

### Type consistency

These names are used the same way across tasks:

- Store and format: `ExportManifest`, `ExportEntry`, `ExportPlan`, `ExportFacts`, `ExportSnapshot`, `ExportArea`, `KeyScanner` / `FileScan`, `ZipDirectory`, `ImportEntry`, `ImportPlan`, `ImportedAgent`, `ImportResult`, `ImportProject`.
- API: `ProjectExportView`, `ProjectImportView`, `ImportedAgentView`, `ExportTickets`.
- Constants: `STAGING_DIR`, `PROJECT_IMPORT_MAX_FILES`, `ZIP_MARGIN_BYTES`.
- Codes: `import_refused`, `import_busy`, `export_refused`, `export_busy`, `export_no_space`.
- The TypeScript view types come only from `generated.ts`. The one hand copy is `PROJECT_IMPORT_BODY_MAX`.

### Proportion

The plan gives signatures, the exact values, test names and the key assertions. It gives no full bodies. Tasks 7 and 8 are the largest because the security rules live there. They are kept apart so the validator can be reviewed alone.

### Open points (names I could not find)

- There is no app version constant. The plan uses `request.app.version` (`"0.1.0"`, set in `main.py`).
- I found no pydantic per-call `extra` override, so `forbid_unknown` stands in for it.
- The exact disconnect behaviour of Starlette 1.6's `StreamingResponse` is not checked. The `try/finally` wrapper does not depend on it.

## SPEC points to raise with the user (I did not change the SPEC)

- **S1 (under-specified, §5):** "The pins header of an imported requirements.txt is not trusted" does not say how. If nothing is done, a header that matches makes the state `not_built`. A run start then installs the sender's pins with no Sync (SPEC §5 "At the start of a run"). The plan removes the header line at import, so the state is `stale` and a run start refuses. This changes the sender's file by one line.
- **S2 (wording):** the SPEC and the design say "Sync needed". The current label of `stale` is "Not synced". The plan keeps "Not synced".
- **S3 (I2, §11):** the snapshot runs synchronously on the event loop. Add a known limit to §11: "An export reads and packs the project on the event loop of the app, so a large export stops other requests for its duration."
- **S4 (new rule):** the export refuses at more than 50,000 files and folders in the parts that go out. This bounds S3's stall. The design said that an export does not refuse a large project; this cap is about the count, not the size, and the user can drop it.
- **S5 (new refusals):** to keep every export importable, the export also refuses: a `canvas.json` or `agent.json` that does not parse; names equal after NFC and case folding (M4 said "refuses or warns"); a path deeper than 32 levels or longer than 1,024 bytes; a requirements file over 256 KiB or not UTF-8. The size and count limits only warn. The export also writes `canvas.json` and `agent.json` again from the parsed model, so their formatting can change and unknown fields are dropped.
- **S6 (count):** "how many names are left out" means dot names, `__pycache__`, temp names, names the app cannot use, and links and special files in the parts that go out. A left-out folder counts once. Other paths outside the app's parts are not counted.
- **S7 (concurrency):** "one export of a project at a time". A new Export of the same project replaces a ticket that was not downloaded, and a `DELETE /api/exports/{token}` gives a slot back. The 409 comes only while that project's file streams, or when two exports wait in the app.
- **S8 (M5 timing):** the browser counts the scripts from the zip directory before the upload. "Scripts" are all `.py` files in the project folder.
- **S9 (route):** the design says `POST /api/projects/import`. L5 and this plan use `POST /api/project-imports`.
- **S10 (body limit):** the design's L5 says "+ 8 MiB + form overhead". The SPEC says "+ 8 MiB for the zip and the form encoding". The plan uses the SPEC: 264 MiB. `importable` is also false when the zip itself is over that limit (possible only with very long paths).
- **S11 (missing):** the SPEC says nothing about an agent with no model at all. The answer says "no model is chosen".
- **S12 (choice):** after an import the app opens the new project, as Create does. The SPEC only says that a toast names it.
- **S13 (not covered):** the import has no free-space check. ENOSPC is a 500, and the staging folder is removed.
- **S14:** the new error code names (`import_refused`, `import_busy`, `export_refused`, `export_busy`, `export_no_space` = 507) are plan choices. They go into the architecture errors table, not the SPEC.

Key files read: `D:\Projects\Wocai_Opus_5_0\.docs\plans\pass-5-project-export-import-design.md`, `D:\Projects\Wocai_Opus_5_0\Wocai\SPEC.md`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\store.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\confined.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\paths.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\commands\files.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\mirror.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\watcher.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\store\config.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\runtime\environment.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\api\projects.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\api\files.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\api\guard.py`, `D:\Projects\Wocai_Opus_5_0\backend\wocai\main.py`, `D:\Projects\Wocai_Opus_5_0\frontend\src\projects\ProjectPicker.tsx`, `D:\Projects\Wocai_Opus_5_0\frontend\src\api\client.ts`, `D:\Projects\Wocai_Opus_5_0\frontend\src\App.tsx` (the canvas toolbar is the `<header className="toolbar">` at lines 245–266).
