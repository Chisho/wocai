### Task 4: Write commands — import, import from project, move, promote

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D1 (every commit green: the frontend edit for `renamed` and the new upload form, until Task 9).

Contract note: `CommandResult.renamed` and `MutationResponse.renamed` map the WRITTEN path to the asked path (`{"files/notes (2).md": "files/notes.md"}`), both project-relative. The contract says "asked path → written path", but RF1 asks for two files with the same asked path in one import, and a dict cannot hold one key twice. The written paths are unique. Task 9's toast reads each pair as "<asked name> was saved as <written name>".
Contract note: `MoveFile` moves every node whose path is `path`, not only an Input node: a Script node in a workspace follows a rename in its folder. A move that would put a node on a path where its type cannot be (a Script node into `files/`) is refused. Folders cannot be moved (R12). `path` and `to` must both be in a folder that can be an import target (`files/**`, `agents/<a>/workspace/**`, `agents/<a>/workflow/**`); a stage's `rules.md` and every file under `runs/` are refused.
Contract note: `ImportFiles` refuses a dropped folder whose target is exactly `agents/<a>/workflow`: a folder there that is not a numbered stage makes `stage_folders` fail for that agent. A single file there is accepted.
Contract note: there is no `tests/test_agent_settings_api.py`; the settings-route tests are in `tests/test_config_api.py`, and the store tests of `append_output` go in `tests/test_pin_output.py` beside the other output-template edits.
Contract note: added helpers — `commands/files.py`: `ImportCaps` (counts one import against the three caps while its bytes are read) and the cap constants; `commands/canvas.py`: `_node_type_for(path)`, which `PlaceFile` and `MoveFile` share; `api/objects.py`: `respond(store, result, project_id)`.

**Agent:** backend-developer.

**Security review (security-expert):** Step 3 in full — `assert_import_target`, `assert_import_source`, `_import_files` (path segments, `assert_writable`, the caps), `_move_file`, `import_from_project` and `_read_capped` (links in the source project, RF2) — and Step 4 (the upload read in chunks, the caps against the upload, the live-run guard on `/move`). Ask the security-expert whether the caps (100 MiB per file, 256 MiB and 1,000 files per import) must be lower: Starlette spools each upload to a temporary file in the app container before the route runs, so the caps bound memory, not that temporary disk use.

**Files:**
- Modify: `backend/wocai/store/paths.py` (add `assert_import_target`, `assert_import_source` after `assert_writable`)
- Modify: `backend/wocai/store/commands/base.py:39-65` (`CommandResult.renamed`)
- Modify: `backend/wocai/store/commands/files.py:5-43` (imports), `:104-178` (`ImportedFile`, `ImportFiles`, `_unique_name` → `unique_name`, `_import_files`; new caps and `ImportCaps`)
- Modify: `backend/wocai/store/commands/canvas.py:9-29` (imports), `:50-56` (after `PlaceFile`: `MoveFile`), `:162-196` (`_place_file` uses `_node_type_for`), `:235-240` (register `MoveFile`)
- Modify: `backend/wocai/store/commands/agents.py:472-498` (`UpdateAgentSettings.append_output`), `:501-543` (`_update_agent_settings`)
- Modify: `backend/wocai/store/commands/__init__.py:42-63, 70-114` (export `MoveFile`)
- Modify: `backend/wocai/store/history.py:10-20` (imports), `:407` (`_SETTINGS_WORDS`), `:410-445` (`describe`: `ImportFiles`, `MoveFile`)
- Modify: `backend/wocai/store/store.py:28-53` (imports), `:72-79` (imports from `paths`); new `import_from_project` after `file_exists` (`:1059`); new `_read_capped` after `_first_line` (`:298`)
- Modify: `backend/wocai/api/objects.py:1-43` (`MutationResponse.renamed`, `respond`, `run`)
- Modify: `backend/wocai/api/files.py:1-14` (imports), `:146-160` (upload), and new routes `/import`, `/move`
- Modify: `backend/wocai/api/config.py:39-45` (`AgentSettingsBody.append_output`)
- Modify: `backend/wocai/main.py:46-84` (`_STATUS_FOR_CODE`)
- Modify (callers of `ImportedFile(name=…)` and `ImportFiles(position=…)`, found with `grep -rn "ImportedFile(\|ImportFiles(" backend`): `backend/tests/test_file_and_graph_commands.py:41-90, 177, 232, 284, 295, 305, 321, 334, 348, 362, 375-388, 416`; `backend/tests/test_undo_redo.py:227`; `backend/tests/test_run_manager.py:87-91`; `backend/tests/test_assistant_canvas_tools.py:245-249`
- Modify (equality tests that now see `append_output`): `backend/tests/test_config_api.py:207-211, 361-365, 390-394`
- Modify: `backend/tests/test_api.py:159` (`MUTATING_ROUTE_COUNT`), `:303` (the walk)
- Test: `backend/tests/test_import.py` (new), `backend/tests/test_move_file.py` (new), `backend/tests/test_pin_output.py`, `backend/tests/test_config_api.py`
- Generated: `backend/openapi.json`, `frontend/src/api/generated.ts`

**Interfaces:**
- Consumes: `Tx` (`write_bytes`, `move`), `confined` (`exists`, `is_dir`, `kind`, `open_file`), `assert_writable`, `normalize_relpath`, `resolve_in_project`, `validate_project_id`, `RunManager.assert_no_live_run`.
- Produces: `paths.assert_import_target(relpath) -> None` (`PathError("import_target", …)`), `paths.assert_import_source(relpath) -> None` (`PathError("import_source", …)`); `ImportedFile(path, content)`; `ImportFiles(project, into="files", files, place=None, source=None)`; `MoveFile(project, path, to)` (CANVAS table); `unique_name(root, folder, name) -> str`; `IMPORT_FILE_MAX_BYTES = 104_857_600`, `IMPORT_TOTAL_MAX_BYTES = 268_435_456`, `IMPORT_MAX_FILES = 1_000`, `ImportCaps`; `CommandResult.renamed: dict[str, str]`, `MutationResponse.renamed: dict[str, str]` (written → asked, see the contract note); `UpdateAgentSettings.append_output: OutputEntry | None = None`; `AgentSettingsBody.append_output: OutputEntry | None = None`; `ProjectStore.import_from_project(target, source, paths, into, author) -> CommandResult`; `describe`: "imported a, b into files/x" (+ " from project <source>"), "renamed a to b"; `POST /projects/{p}/files` (multipart: `into`, optional `x` and `y`, `uploads`), `POST /projects/{p}/import` (`ImportFromProjectBody`), `POST /projects/{p}/move` (`MoveBody`); error codes `import_target` (400), `import_source` (400), `import_too_large` (413), `import_too_many` (413).

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_import.py` (new):

```python
"""Phase 9 Task 4 (R9, SPEC §4 Import): files into a folder of the project,
from this computer or from another project — one import, one history entry,
Undo removes the copies. A name that exists gets a number."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

import wocai.store.commands.files as file_commands
from tests.run_fixtures import make_run
from wocai.main import create_app
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import Author, CreateAgent, CreateProject, ImportedFile, ImportFiles
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)
posix_only = pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    for name in ("demo", "other"):
        await made.apply(CreateProject(name=name), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await made.apply(CreateAgent(project="other", name="reader", position=ORIGIN), USER)
    return made


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def one(path: str, content: bytes = b"x") -> ImportedFile:
    return ImportedFile(path=path, content=content)


# -- RF1: a name that exists, twice in one request ------------------------


async def test_two_files_named_like_an_existing_one_get_two_numbers_in_one_entry(store):
    root = store.project_root("demo")
    await store.apply(ImportFiles(project="demo", files=[one("notes.md", b"first")]), USER)
    before = len(store.history("demo").entries)
    result = await store.apply(
        ImportFiles(project="demo", files=[one("notes.md", b"A"), one("notes.md", b"B")]), USER
    )
    assert (root / "files" / "notes (2).md").read_bytes() == b"A"
    assert (root / "files" / "notes (3).md").read_bytes() == b"B"
    assert result.renamed == {
        "files/notes (2).md": "files/notes.md",
        "files/notes (3).md": "files/notes.md",
    }
    entries = store.history("demo").entries
    assert len(entries) == before + 1
    assert entries[-1].command == "ImportFiles" and entries[-1].reversible
    assert entries[-1].summary == "imported notes (2).md, notes (3).md into files"
    await store.undo("demo", USER)
    assert names(root / "files") == ["notes.md"]
    assert (root / "files" / "notes.md").read_bytes() == b"first"
    await store.redo("demo", USER)
    assert names(root / "files") == ["notes (2).md", "notes (3).md", "notes.md"]


# -- the target folder ----------------------------------------------------


async def test_a_dropped_folder_keeps_its_structure_and_only_its_top_name_gets_a_number(store):
    root = store.project_root("demo")
    (root / "files" / "data").mkdir()
    result = await store.apply(
        ImportFiles(project="demo", files=[one("data/a.csv", b"a"), one("data/sub/b.csv", b"b")]),
        USER,
    )
    assert (root / "files" / "data (2)" / "a.csv").read_bytes() == b"a"
    assert (root / "files" / "data (2)" / "sub" / "b.csv").read_bytes() == b"b"
    assert result.renamed == {
        "files/data (2)/a.csv": "files/data/a.csv",
        "files/data (2)/sub/b.csv": "files/data/sub/b.csv",
    }
    assert store.history("demo").entries[-1].summary == "imported data (2) into files"
    await store.undo("demo", USER)
    assert names(root / "files") == ["data"]


async def test_one_path_twice_in_a_dropped_folder_is_refused_before_any_write(store):
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(
            ImportFiles(project="demo", files=[one("data/a.csv"), one("data/a.csv")]), USER
        )
    assert exc.value.code == "name_conflict"
    assert names(store.project_root("demo") / "files") == []
    assert len(store.history("demo").entries) == before


async def test_an_import_into_a_workspace_makes_no_node(store):
    root = store.project_root("demo")
    await store.apply(
        ImportFiles(project="demo", into="agents/extractor/workspace", files=[one("tool.py", b"print(1)\n")]),
        USER,
    )
    assert (root / "agents" / "extractor" / "workspace" / "tool.py").is_file()
    assert [node.type for node in read_canvas(root).nodes] == ["agent"]


async def test_a_canvas_drop_makes_one_input_node_per_file_fanned_out(store):
    root = store.project_root("demo")
    await store.apply(
        ImportFiles(project="demo", files=[one("a.txt"), one("b.txt")], place=Position(x=100, y=100)),
        USER,
    )
    inputs = [node for node in read_canvas(root).nodes if node.type == "input"]
    assert sorted(node.path for node in inputs) == ["files/a.txt", "files/b.txt"]
    assert {(node.position.x, node.position.y) for node in inputs} == {(100, 100), (100, 190)}


@pytest.mark.parametrize(
    "into",
    [
        ".",
        "agents",
        "agents/extractor",
        "agents/extractor/runs",
        "agents/extractor/soul.md",
        "history",
        "assistant",
        "environment",
        "Files",
    ],
)
async def test_an_import_into_a_folder_that_is_not_a_target_is_refused(store, into):
    with pytest.raises(PathError) as exc:
        await store.apply(ImportFiles(project="demo", into=into, files=[one("x.txt")]), USER)
    assert exc.value.code == "import_target"


async def test_a_canvas_drop_into_a_workspace_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(
            ImportFiles(project="demo", into="agents/extractor/workspace", files=[one("a.txt")], place=ORIGIN),
            USER,
        )
    assert exc.value.code == "import_target"


async def test_a_folder_dropped_straight_into_a_workflow_folder_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(
            ImportFiles(project="demo", into="agents/extractor/workflow", files=[one("notes/a.md")]), USER
        )
    assert exc.value.code == "import_target"
    await store.apply(
        ImportFiles(project="demo", into="agents/extractor/workflow", files=[one("readme.md")]), USER
    )
    assert (store.project_root("demo") / "agents/extractor/workflow/readme.md").is_file()


@pytest.mark.parametrize("bad", ["../evil.txt", "a/../b.txt", "/etc/x", "a\\b.txt", "con.txt", ""])
async def test_a_name_that_is_not_a_safe_relative_path_is_refused(store, bad):
    with pytest.raises(PathError):
        await store.apply(ImportFiles(project="demo", files=[one(bad)]), USER)
    assert names(store.project_root("demo") / "files") == []


async def test_an_empty_import_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(ImportFiles(project="demo", files=[]), USER)
    assert exc.value.code == "invalid_name"


# -- from another project -----------------------------------------------


async def test_files_from_another_project_land_flat_and_the_source_does_not_change(store):
    source = store.project_root("other")
    demo = store.project_root("demo")
    (source / "files" / "a").mkdir()
    (source / "files" / "a" / "x.md").write_text("one", encoding="utf-8")
    (source / "agents" / "reader" / "workspace" / "x.md").write_text("two", encoding="utf-8")
    await make_run(store, "r1", {"report.md": "three"}, agent="reader", project="other")
    result = await store.import_from_project(
        "demo",
        "other",
        ["files/a/x.md", "agents/reader/workspace/x.md", "agents/reader/runs/r1/report.md"],
        "files",
        USER,
    )
    assert names(demo / "files") == ["report.md", "x (2).md", "x.md"]
    assert (demo / "files" / "x.md").read_text(encoding="utf-8") == "one"
    assert (demo / "files" / "x (2).md").read_text(encoding="utf-8") == "two"
    assert result.renamed == {"files/x (2).md": "files/x.md"}
    entry = store.history("demo").entries[-1]
    assert entry.summary == "imported x.md, x (2).md, report.md into files from project other"
    assert [node.type for node in read_canvas(demo).nodes] == ["agent"]
    assert (source / "files" / "a" / "x.md").read_text(encoding="utf-8") == "one"


@posix_only
@pytest.mark.parametrize("points_at", ["outside", "a target file", "the target folder", "its own canvas"])
async def test_a_link_in_the_source_project_is_refused_and_nothing_is_written(store, tmp_path, points_at):
    """RF2: a link in the source project — out of it, at the target project,
    or even inside the source — is refused, and the import writes nothing,
    not even the files before the link."""
    source = store.project_root("other")
    demo = store.project_root("demo")
    (source / "files" / "real.txt").write_text("real", encoding="utf-8")
    (demo / "files" / "mine.txt").write_text("mine", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    path = "files/link.txt"
    if points_at == "outside":
        os.symlink(outside, source / "files" / "link.txt")
    elif points_at == "a target file":
        os.symlink(demo / "files" / "mine.txt", source / "files" / "link.txt")
    elif points_at == "the target folder":
        os.symlink(demo / "files", source / "files" / "through")
        path = "files/through/mine.txt"
    else:
        os.symlink(source / "canvas.json", source / "files" / "link.txt")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.import_from_project("demo", "other", ["files/real.txt", path], "files", USER)
    assert exc.value.code == "path_outside_project"
    assert names(demo / "files") == ["mine.txt"]
    assert len(store.history("demo").entries) == before


@pytest.mark.parametrize(
    "path",
    [
        "canvas.json",
        "history/log.jsonl",
        "assistant/memory.md",
        "files",
        "agents/reader/soul.md",
        "agents/reader/agent.json",
        "agents/reader/workflow/notes.md",
        "agents/reader/runs/r1/run.json",
        "agents/reader/runs/r1/RUN.JSON",
        "environment/requirements.in",
    ],
)
async def test_a_source_outside_the_allowed_folders_is_refused(store, path):
    with pytest.raises(PathError) as exc:
        await store.import_from_project("demo", "other", [path], "files", USER)
    assert exc.value.code == "import_source"


async def test_a_project_cannot_import_from_itself(store):
    (store.project_root("demo") / "files" / "a.txt").write_text("a", encoding="utf-8")
    with pytest.raises(PathError) as exc:
        await store.import_from_project("demo", "demo", ["files/a.txt"], "files", USER)
    assert exc.value.code == "import_source"


async def test_the_caps_refuse_an_import_before_anything_is_written(store, monkeypatch):
    source = store.project_root("other")
    for name in ("big.txt", "a.txt", "b.txt"):
        (source / "files" / name).write_bytes(b"12345")
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 4)
    with pytest.raises(PathError) as exc:
        await store.import_from_project("demo", "other", ["files/big.txt"], "files", USER)
    assert exc.value.code == "import_too_large"
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 8)
    with pytest.raises(PathError) as exc:
        await store.import_from_project("demo", "other", ["files/a.txt", "files/b.txt"], "files", USER)
    assert exc.value.code == "import_too_large"
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 100)
    monkeypatch.setattr(file_commands, "IMPORT_MAX_FILES", 1)
    with pytest.raises(PathError) as exc:
        await store.import_from_project("demo", "other", ["files/a.txt", "files/b.txt"], "files", USER)
    assert exc.value.code == "import_too_many"
    assert names(store.project_root("demo") / "files") == []


# -- over HTTP ------------------------------------------------------------


@pytest.fixture
async def http(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for name in ("demo", "other"):
            await client.post("/api/projects", json={"name": name})
            await app.state.environments.wait_idle(name)
        await client.post("/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
        yield client, tmp_path / "projects"


async def test_an_upload_keeps_a_dropped_folder_and_names_the_renamed_files(http):
    client, projects = http
    (projects / "demo" / "files" / "notes.md").write_text("x", encoding="utf-8")
    response = await client.post(
        "/api/projects/demo/files",
        data={"into": "files"},
        files=[
            ("uploads", ("notes.md", b"A", "text/markdown")),
            ("uploads", ("notes.md", b"B", "text/markdown")),
            ("uploads", ("data/sub/c.csv", b"c", "text/csv")),
        ],
    )
    assert response.status_code == 200, response.text
    assert response.json()["renamed"] == {
        "files/notes (2).md": "files/notes.md",
        "files/notes (3).md": "files/notes.md",
    }
    assert (projects / "demo" / "files" / "data" / "sub" / "c.csv").read_bytes() == b"c"
    assert [n for n in response.json()["project"]["canvas"]["nodes"] if n["type"] == "input"] == []


async def test_an_upload_with_x_and_y_is_a_canvas_drop(http):
    client, _ = http
    response = await client.post(
        "/api/projects/demo/files",
        data={"x": "10", "y": "20"},
        files={"uploads": ("a.txt", b"a", "text/plain")},
    )
    inputs = [n for n in response.json()["project"]["canvas"]["nodes"] if n["type"] == "input"]
    assert [(n["path"], n["position"]) for n in inputs] == [("files/a.txt", {"x": 10.0, "y": 20.0})]


async def test_an_upload_with_one_coordinate_or_into_a_bad_folder_is_refused(http):
    client, projects = http
    one_side = await client.post(
        "/api/projects/demo/files", data={"x": "1"}, files={"uploads": ("a.txt", b"a", "text/plain")}
    )
    assert one_side.status_code == 400 and one_side.json()["error"]["code"] == "invalid_name"
    bad = await client.post(
        "/api/projects/demo/files",
        data={"into": "agents/extractor"},
        files={"uploads": ("a.txt", b"a", "text/plain")},
    )
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "import_target"
    assert names(projects / "demo" / "files") == []


async def test_an_upload_over_a_cap_is_413_and_writes_nothing(http, monkeypatch):
    client, projects = http
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 4)
    big = await client.post(
        "/api/projects/demo/files", files={"uploads": ("a.txt", b"12345", "text/plain")}
    )
    assert big.status_code == 413 and big.json()["error"]["code"] == "import_too_large"
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(file_commands, "IMPORT_MAX_FILES", 1)
    many = await client.post(
        "/api/projects/demo/files",
        files=[("uploads", ("a.txt", b"a", "text/plain")), ("uploads", ("b.txt", b"b", "text/plain"))],
    )
    assert many.status_code == 413 and many.json()["error"]["code"] == "import_too_many"
    assert names(projects / "demo" / "files") == []


async def test_an_import_from_another_project_over_http(http):
    client, projects = http
    (projects / "other" / "files" / "src.md").write_text("s", encoding="utf-8")
    response = await client.post(
        "/api/projects/demo/import",
        json={"source": "other", "paths": ["files/src.md"], "into": "agents/extractor/workspace"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["renamed"] == {}
    assert (projects / "demo" / "agents/extractor/workspace/src.md").read_text(encoding="utf-8") == "s"
    ghost = await client.post(
        "/api/projects/demo/import", json={"source": "ghost", "paths": ["files/x"], "into": "files"}
    )
    assert ghost.status_code == 404
```

`backend/tests/test_move_file.py` (new):

```python
"""Phase 9 Task 4 (R12): MoveFile — rename or move one file. A node on the
file follows it, in the same history entry, and one Undo moves both back."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.run_fixtures import make_run
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateScript,
    CreateStage,
    ImportedFile,
    ImportFiles,
    MoveFile,
    WriteFile,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await made.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await made.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    return made


async def test_renaming_an_input_file_moves_its_node_in_one_undoable_entry(store):
    root = store.project_root("demo")
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="in.txt", content=b"I")], place=ORIGIN), USER
    )
    node_id = next(node.id for node in read_canvas(root).nodes if node.type == "input")
    before = len(store.history("demo").entries)
    await store.apply(MoveFile(project="demo", path="files/in.txt", to="files/renamed.txt"), USER)
    assert not (root / "files" / "in.txt").exists()
    assert (root / "files" / "renamed.txt").read_bytes() == b"I"
    assert read_canvas(root).node(node_id).path == "files/renamed.txt"
    entries = store.history("demo").entries
    assert len(entries) == before + 1
    assert entries[-1].command == "MoveFile" and entries[-1].reversible
    assert entries[-1].summary == "renamed files/in.txt to files/renamed.txt"
    await store.undo("demo", USER)
    assert (root / "files" / "in.txt").read_bytes() == b"I"
    assert not (root / "files" / "renamed.txt").exists()
    assert read_canvas(root).node(node_id).path == "files/in.txt"


async def test_a_file_moves_into_a_sub_folder_that_exists(store):
    root = store.project_root("demo")
    (root / "files" / "sub").mkdir()
    await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/sub/a.txt"), USER)
    assert (root / "files" / "sub" / "a.txt").read_text(encoding="utf-8") == "A"


async def test_a_workspace_script_keeps_its_node_when_it_is_renamed_in_its_folder(store):
    root = store.project_root("demo")
    created = await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    await store.apply(
        MoveFile(
            project="demo", path="agents/extractor/workspace/tool.py", to="agents/extractor/workspace/parse.py"
        ),
        USER,
    )
    node = read_canvas(root).node(created.node_id)
    assert (node.type, node.path) == ("script", "agents/extractor/workspace/parse.py")


async def test_a_script_node_cannot_follow_its_file_into_files(store):
    root = store.project_root("demo")
    await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    with pytest.raises(PathError) as exc:
        await store.apply(
            MoveFile(project="demo", path="agents/extractor/workspace/tool.py", to="files/tool.py"), USER
        )
    assert exc.value.code == "invalid_name"
    assert (root / "agents" / "extractor" / "workspace" / "tool.py").is_file()


async def test_a_name_that_exists_is_a_conflict_and_nothing_moves(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/b.txt", text="B"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/b.txt"), USER)
    assert exc.value.code == "name_conflict"
    assert (root / "files" / "a.txt").read_text(encoding="utf-8") == "A"
    assert (root / "files" / "b.txt").read_text(encoding="utf-8") == "B"


@pytest.mark.parametrize(
    "path, to",
    [
        ("canvas.json", "files/canvas.json"),
        ("files/a.txt", "history/a.txt"),
        ("files/a.txt", "assistant/a.txt"),
        ("files/a.txt", "canvas.json"),
        ("agents/extractor/soul.md", "files/soul.md"),
        ("agents/extractor/agent.json", "agents/extractor/workspace/agent.json"),
        ("agents/extractor/workflow/10-extract/rules.md", "agents/extractor/workflow/10-extract/old.md"),
        ("agents/extractor/runs/r1/out.txt", "files/out.txt"),
        ("files/a.txt", "agents/extractor/runs/r1/a.txt"),
        ("files/a.txt", "environment/a.txt"),
        ("files/a.txt", "../a.txt"),
        ("files/a.txt", "files/a.txt"),
    ],
)
async def test_a_move_from_or_to_a_place_where_files_are_not_renamed_is_refused(store, path, to):
    await make_run(store, "r1", {"out.txt": "o"})
    with pytest.raises(PathError):
        await store.apply(MoveFile(project="demo", path=path, to=to), USER)
    assert (store.project_root("demo") / "files" / "a.txt").read_text(encoding="utf-8") == "A"


async def test_a_folder_a_missing_file_and_a_missing_target_folder_are_refused(store):
    root = store.project_root("demo")
    (root / "files" / "dir").mkdir()
    with pytest.raises(PathError) as folder:
        await store.apply(MoveFile(project="demo", path="files/dir", to="files/dir2"), USER)
    assert folder.value.code == "invalid_name"
    with pytest.raises(PathError) as missing:
        await store.apply(MoveFile(project="demo", path="files/nope.txt", to="files/b.txt"), USER)
    assert missing.value.code == "not_found"
    with pytest.raises(PathError) as no_parent:
        await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/nope/a.txt"), USER)
    assert no_parent.value.code == "not_found"


@pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")
async def test_a_link_is_not_moved(store, tmp_path):
    root = store.project_root("demo")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    os.symlink(outside, root / "files" / "out.txt")
    os.symlink(root / "files" / "a.txt", root / "files" / "inner.txt")
    for name in ("out.txt", "inner.txt"):
        with pytest.raises(PathError):
            await store.apply(MoveFile(project="demo", path=f"files/{name}", to=f"files/moved-{name}"), USER)
        assert (root / "files" / name).is_symlink()
```

`backend/tests/test_pin_output.py` (add `OutputEntry` to the import from `wocai.store.commands`):

```python
async def test_append_output_adds_one_entry_and_keeps_the_pins(store):
    """R11: Promote sends one entry; the store appends it under the lock,
    so a pin set since the panel loaded the template is not lost."""
    await pin(store, "r1")
    await store.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor",
            append_output=OutputEntry(name="notes.md", description="Promoted."),
        ),
        USER,
    )
    assert template(store) == [
        {"name": "report.md", "description": "The report.", "pin": "r1"},
        {"name": "notes.md", "description": "Promoted.", "pin": None},
    ]
    entry = store.history("demo").entries[-1]
    assert entry.command == "UpdateAgentSettings"
    assert entry.summary == "changed extractor's output template"
    await store.undo("demo", USER)
    assert [item["name"] for item in template(store)] == ["report.md"]


async def test_append_output_refuses_a_name_the_template_holds(store):
    with pytest.raises(PathError) as exc:
        await store.apply(
            UpdateAgentSettings(project="demo", agent="extractor", append_output=OutputEntry(name="REPORT.md")),
            USER,
        )
    assert exc.value.code == "name_conflict"


async def test_append_output_never_comes_with_outputs_or_a_pin(store):
    for extra in ({"outputs": []}, {"pin": PinEdit(name="report.md", run_id="r1")}):
        with pytest.raises(PathError) as exc:
            await store.apply(
                UpdateAgentSettings(
                    project="demo", agent="extractor", append_output=OutputEntry(name="x.md"), **extra
                ),
                USER,
            )
        assert exc.value.code == "invalid_name"
    assert [item["name"] for item in template(store)] == ["report.md"]
```

`backend/tests/test_config_api.py`, a new test:

```python
async def test_append_output_through_the_settings_route(app_and_mock):
    """R11: the Files panel's Promote is one PATCH with `append_output`."""
    http, _, _ = app_and_mock
    settings = "/api/projects/demo/agents/extractor/settings"
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post("/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
        await http.patch(settings, json={"outputs": [{"name": "report.md"}]})
        appended = await http.patch(
            settings, json={"append_output": {"name": "notes.md", "description": "Promoted."}}
        )
        assert appended.status_code == 200, appended.text
        current = (await http.get(settings)).json()
        again = await http.patch(settings, json={"append_output": {"name": "notes.md"}})
        both = await http.patch(settings, json={"outputs": [], "append_output": {"name": "x.md"}})
        history = (await http.get("/api/projects/demo/history")).json()
    assert [item["name"] for item in current["outputs"]] == ["report.md", "notes.md"]
    assert current["append_output"] is None
    assert again.status_code == 409 and again.json()["error"]["code"] == "name_conflict"
    assert both.status_code == 400 and both.json()["error"]["code"] == "invalid_name"
    assert history["entries"][0]["summary"] == "changed extractor's output template"  # newest first
```

The three equality tests in `test_config_api.py` that compare the whole settings view (lines 207-211, 361-365, 390-394) add `"append_output": None` to the expected dict: the GET answers with `AgentSettingsBody`, which now carries the field.

The callers of the old `ImportFiles` shape change in this step too (they fail on the new names until Step 3):
- `tests/test_file_and_graph_commands.py`: in each `ImportFiles(...)` call (lines 43, 58, 72, 86, 177, 232, 284, 295, 305, 321, 334, 348, 362, 379, 416) `ImportedFile(name=` becomes `ImportedFile(path=` and the call's `position=` becomes `place=`. `test_a_name_collision_on_import_gets_a_numeric_suffix` (line 80) expects `["dup (2).txt", "dup.txt"]`. `test_importing_a_filename_containing_a_separator_is_refused` (375-388) is replaced by:

```python
async def test_an_import_name_with_a_separator_is_a_dropped_folder(store):
    """Phase 9 (R9): `a/b.txt` is a file in a dropped folder, kept as
    files/a/b.txt. A traversal or a Windows separator is still refused."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a/b.txt", content=b"x")], place=ORIGIN),
        USER,
    )
    assert (store.project_root("demo") / "files" / "a" / "b.txt").read_bytes() == b"x"
    for bad in ("a/../b.txt", "a\\b.txt"):
        with pytest.raises(PathError) as exc:
            await store.apply(
                ImportFiles(project="demo", files=[ImportedFile(path=bad, content=b"x")], place=ORIGIN),
                USER,
            )
        assert exc.value.code == "invalid_name"
```

- `tests/test_undo_redo.py:227`, `tests/test_run_manager.py:87-91`, `tests/test_assistant_canvas_tools.py:245-249`: `ImportedFile(name=` → `ImportedFile(path=` and `position=` → `place=` in the `ImportFiles` call.

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_import.py tests/test_move_file.py tests/test_pin_output.py tests/test_config_api.py tests/test_file_and_graph_commands.py -q`
Expected: FAIL — `ImportError: cannot import name 'MoveFile' from 'wocai.store.commands'` while `test_move_file.py` is collected; in `test_import.py`, a pydantic `ValidationError` (`ImportedFile` has no field `path`, `ImportFiles` needs `position`); `UpdateAgentSettings` has no field `append_output`; the settings route ignores `append_output`.

- [ ] **Step 3: Implement the commands and the store** *(security-expert reviews this step)*

`backend/wocai/store/paths.py`, after `assert_writable` (the folder names are literals here: `layout.py` imports this module, so this module cannot import `WORKFLOW_DIR`):

```python
def assert_import_target(relpath: str) -> None:
    """Refuse a folder that is not an import target (R9): files/ and its
    folders, and an agent's workspace/ and workflow/ and their folders.
    Every other folder — the project root, agents/<a>/ itself, runs/,
    environment/, the store-owned folders — refuses an import. Exact names:
    a case variant is refused, fail closed."""
    parts = normalize_relpath(relpath).parts
    allowed = (len(parts) >= 1 and parts[0] == "files") or (
        len(parts) >= 3 and parts[0] == "agents" and parts[2] in ("workspace", "workflow")
    )
    if not allowed:
        raise PathError(
            "import_target",
            f"{relpath!r} is not a folder files can be imported into. Import into files/, "
            "an agent's workspace/ or its workflow/.",
        )


def assert_import_source(relpath: str) -> None:
    """Refuse a file of another project that may not be imported (R9). A
    source is a file under files/, under an agent's workspace/, or in one
    of its run folders — never a run's run.json (the run's state, not a
    deliverable), never a store-owned path. A check by name: the read goes
    through `confined`, which follows no link."""
    parts = normalize_relpath(relpath).parts
    allowed = (
        (len(parts) >= 2 and parts[0] == "files")
        or (len(parts) >= 4 and parts[0] == "agents" and parts[2] == "workspace")
        or (
            len(parts) >= 5
            and parts[0] == "agents"
            and parts[2] == "runs"
            and parts[-1].casefold() != "run.json"
        )
    )
    if not allowed:
        raise PathError(
            "import_source",
            f"{relpath!r} cannot be imported. Import files under files/, an agent's "
            "workspace/ or a run folder (not run.json).",
        )
```

`backend/wocai/store/commands/base.py`, in `CommandResult` after `skipped`:

```python
    renamed: dict[str, str] = Field(default_factory=dict)
    """An import's written path → the path it asked for, for each file whose
    name was taken (R9: `notes (2).md`). Keyed by the written path: two
    files of one import can ask for the same name (RF1)."""
```

`backend/wocai/store/commands/files.py`:
- Imports: add `from wocai.store.layout import WORKFLOW_DIR`; from `wocai.store.paths` add `assert_import_target` and `normalize_relpath`.
- Lines 104-178 are replaced:

```python
IMPORT_FILE_MAX_BYTES = 104_857_600
"""One imported file: 100 MiB (R9)."""
IMPORT_TOTAL_MAX_BYTES = 268_435_456
"""All files of one import together: 256 MiB (R9)."""
IMPORT_MAX_FILES = 1_000
"""Files in one import (R9)."""


class ImportCaps:
    """Counts one import against the three caps while its bytes are read,
    so a file over a cap is refused before the rest of it is held in
    memory. The caps are read when they are checked, not when this class
    is made."""

    def __init__(self) -> None:
        self.count = 0
        self.total = 0
        self._current = 0

    def next_file(self, name: str) -> None:
        self.count += 1
        self._current = 0
        if self.count > IMPORT_MAX_FILES:
            raise PathError(
                "import_too_many",
                f"An import holds at most {IMPORT_MAX_FILES} files; {name!r} is file {self.count}",
            )

    def add(self, name: str, size: int) -> None:
        self._current += size
        self.total += size
        if self._current > IMPORT_FILE_MAX_BYTES:
            raise PathError(
                "import_too_large",
                f"{name!r} is larger than {IMPORT_FILE_MAX_BYTES} bytes, the limit for one imported file",
            )
        if self.total > IMPORT_TOTAL_MAX_BYTES:
            raise PathError(
                "import_too_large",
                f"The import is larger than {IMPORT_TOTAL_MAX_BYTES} bytes, the limit for one import",
            )


class ImportedFile(BaseModel):
    path: str
    """Relative to the import's `into`: a name, or `folder/sub/name` for a
    file of a dropped folder. Each segment must pass `validate_segment`."""
    content: bytes


class ImportFiles(Command):
    """Files copied into one folder of the project (SPEC §4 Import, R9):
    from this computer, or from another project (`import_from_project`).
    One import is one entry, so one Undo removes the copies."""

    project: str
    into: str = "files"
    files: list[ImportedFile]
    place: Position | None = None
    """A drop on the canvas: one Input node per file, fanned out from this
    point. Only into files/."""
    source: str | None = None
    """The project the files came from, for the entry's summary."""
```

(`WriteFile`, `DeleteFile`, `AppendFile`, `AppendAssistantLog`, `RecordAssistantTurn` stay where they are.)

```python
def unique_name(root: Path, folder: str, name: str) -> str:
    """`name`, or else `stem (2).ext`, `stem (3).ext` … — the first name
    that nothing in `folder` holds (R9). A link at a name counts as taken."""
    candidate = PurePosixPath(name)
    stem, suffix = candidate.stem, candidate.suffix
    result, number = name, 1
    while confined.exists(root, f"{folder}/{result}"):
        number += 1
        result = f"{stem} ({number}){suffix}"
    return result


def _unique_folder_name(root: Path, folder: str, name: str) -> str:
    """A dropped folder's name: `name`, or `name (2)`, `name (3)` … — the
    number goes after the whole name, as a folder has no extension."""
    result, number = name, 1
    while confined.exists(root, f"{folder}/{result}"):
        number += 1
        result = f"{name} ({number})"
    return result


def _is_workflow_folder(parts: tuple[str, ...]) -> bool:
    return len(parts) == 3 and parts[0] == "agents" and parts[2] == WORKFLOW_DIR


def _import_files(tx: Tx, canvas: Canvas, cmd: ImportFiles) -> CommandResult:
    into = normalize_relpath(cmd.into).as_posix()
    assert_import_target(into)
    if not cmd.files:
        raise PathError("invalid_name", "An import names at least one file")
    asked = [normalize_relpath(item.path).parts for item in cmd.files]
    if any(not parts for parts in asked):
        raise PathError("invalid_name", "An imported file needs a name")
    into_parts = PurePosixPath(into).parts
    if cmd.place is not None and into_parts[0] != "files":
        raise PathError("import_target", f"A drop on the canvas imports into files/, not into {into!r}")
    if _is_workflow_folder(into_parts) and any(len(parts) > 1 for parts in asked):
        raise PathError(
            "import_target",
            f"A folder in {into}/ must be a numbered stage. Add a stage, then import into its folder.",
        )
    # A dropped folder's top name is new or gets a number, so a path in it
    # can be taken only by this same import: refused before any write.
    nested = [parts for parts in asked if len(parts) > 1]
    if len(set(nested)) != len(nested):
        twice = next(parts for parts in nested if nested.count(parts) > 1)
        raise PathError("name_conflict", f"{'/'.join((into, *twice))!r} is named twice in this import")
    caps = ImportCaps()
    for item in cmd.files:
        caps.next_file(item.path)
        caps.add(item.path, len(item.content))
    resolve_in_project(tx.root, into)
    if not confined.is_dir(tx.root, into):
        # Tx would make the folder on the way to the write. A folder that
        # vanished mid-request is reported, not repaired.
        raise PathError("not_found", f"{into}/{asked[0][0]}: the folder {into}/ is missing")
    folders: dict[str, str] = {}
    changed: list[str] = []
    renamed: dict[str, str] = {}
    for offset, (item, parts) in enumerate(zip(cmd.files, asked)):
        if len(parts) == 1:
            top = unique_name(tx.root, into, parts[0])
        else:
            # A dropped folder: only its top name gets a number, once for
            # all of its files.
            if parts[0] not in folders:
                folders[parts[0]] = _unique_folder_name(tx.root, into, parts[0])
            top = folders[parts[0]]
        relpath = "/".join((into, top, *parts[1:]))
        wanted = "/".join((into, *parts))
        assert_writable(tx.root, relpath)
        tx.write_bytes(relpath, item.content)
        changed.append(relpath)
        if relpath != wanted:
            renamed[relpath] = wanted
        if cmd.place is not None:
            canvas.nodes.append(
                Node(
                    id=new_id("n"),
                    type="input",
                    path=relpath,
                    # Fan out so a drop of many files does not stack nodes on one point.
                    position=Position(x=cmd.place.x, y=cmd.place.y + offset * 90),
                )
            )
    return CommandResult(changed_paths=changed, renamed=renamed)
```

`_unique_name` (the old `report-1.md` form) is deleted; `grep -rn "_unique_name" backend` must find nothing.

`backend/wocai/store/commands/canvas.py`:
- Imports: `from typing import Literal`; from `wocai.store.paths` add `assert_import_target`.
- After `PlaceFile`:

```python
class MoveFile(Command):
    """Rename or move one file (R12). A node on the file follows it, in the
    same entry. A folder is not moved (Phase 9)."""

    project: str
    path: str
    to: str
```

- `_node_type_for`, and `_place_file` on it (lines 162-196):

```python
def _node_type_for(path: str) -> Literal["input", "script"] | None:
    """The node a file at `path` may have: an Input for a file at any depth
    under files/ (BUG-017: the Files panel lists files/ recursively, so a
    folder dropped in whole must be placeable file by file), a Script for a
    .py in an agent's workspace or in a stage's scripts folder. None: the
    file has no node of its own."""
    parts = PurePosixPath(path).parts
    if not parts:
        return None
    if parts[0] == "files" and len(parts) >= 2:
        return "input"
    if parts[-1].endswith(".py") and (
        (len(parts) == 4 and parts[0] == "agents" and parts[2] == "workspace")
        or (len(parts) == 6 and parts[0] == "agents" and parts[2] == WORKFLOW_DIR and parts[4] == "scripts")
    ):
        return "script"
    return None


def _place_file(tx: Tx, canvas: Canvas, cmd: PlaceFile) -> CommandResult:
    path = normalize_relpath(cmd.path).as_posix()
    resolve_in_project(tx.root, path)
    if not confined.is_file(tx.root, path):
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    parts = PurePosixPath(path).parts
    if len(parts) >= 4 and parts[0] == "agents" and parts[2] == "runs":
        # SPEC §2, §12: what a run produced reaches the canvas through the
        # agent's output template, never as a node of its own.
        raise PathError(
            "invalid_name",
            f"{cmd.path!r} is a file of a run and has no node of its own — promote it "
            "to the agent's output template instead.",
        )
    node_type = _node_type_for(path)
    if node_type is None:
        raise PathError(
            "invalid_name",
            f"{cmd.path!r} is part of an agent or a stage and has no node of its own. "
            "Files under files/, or scripts in a workspace or a stage's scripts folder, "
            "can be placed.",
        )
    if any(node.path == path for node in canvas.nodes):
        raise PathError("name_conflict", f"{cmd.path!r} already has a node")
    node = Node(id=new_id("n"), type=node_type, path=path, position=cmd.position)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id)
```

- `_move_file`, before the handler table:

```python
def _assert_renamable(path: str) -> None:
    """A file may be renamed or moved only where files can be imported
    (files/, an agent's workspace/ or workflow/). A run's files are records;
    a stage's rules.md is the stage itself."""
    parts = PurePosixPath(path).parts
    if len(parts) >= 3 and parts[0] == "agents" and parts[2] == "runs":
        raise PathError(
            "invalid_name",
            f"{path!r} is in a run folder: a run's files are records. Delete the run as a whole instead.",
        )
    if len(parts) == 5 and parts[0] == "agents" and parts[2] == WORKFLOW_DIR and parts[4] == "rules.md":
        raise PathError("invalid_name", f"{path!r} is the rules of a stage. Rename the stage instead.")
    try:
        assert_import_target(PurePosixPath(path).parent.as_posix())
    except PathError:
        raise PathError(
            "invalid_name",
            f"{path!r} is not in a folder where a file can be renamed: files/, "
            "an agent's workspace/ or its workflow/.",
        ) from None


def _move_file(tx: Tx, canvas: Canvas, cmd: MoveFile) -> CommandResult:
    path = normalize_relpath(cmd.path).as_posix()
    to = normalize_relpath(cmd.to).as_posix()
    if path == to:
        raise PathError("invalid_name", f"{path!r} already has that name")
    _assert_renamable(path)
    _assert_renamable(to)
    assert_writable(tx.root, path)
    assert_writable(tx.root, to)
    what = confined.kind(tx.root, path)
    if what is None:
        raise PathError("not_found", f"{path!r} is not a file in this project")
    if what != "file":
        thing = "folder" if what == "dir" else "link"
        raise PathError("invalid_name", f"{path!r} is a {thing}; only a file can be renamed")
    if confined.exists(tx.root, to):
        raise PathError("name_conflict", f"{to!r} already exists")
    parent = PurePosixPath(to).parent.as_posix()
    if not confined.is_dir(tx.root, parent):
        raise PathError("not_found", f"{parent!r} is not a folder in this project")
    followers = [node for node in canvas.nodes if node.path == path]
    for node in followers:
        if node.type != _node_type_for(to):
            raise PathError(
                "invalid_name",
                f"{path!r} is shown by a {node.type} node, which cannot show {to!r}. Choose a "
                f"name where a {node.type} file can be, or remove the node first.",
            )
    tx.move(path, to)
    for node in followers:
        node.path = to
    return CommandResult(changed_paths=[path, to])
```

- Register: `CANVAS_HANDLERS[MoveFile] = _move_file`.

`backend/wocai/store/commands/__init__.py`: export `MoveFile` from `canvas` (import list and `__all__`).

`backend/wocai/store/commands/agents.py`:
- `UpdateAgentSettings` (lines 472-495) gets, after `pin`:

```python
    append_output: OutputEntry | None = None
    """One entry added at the end of the output template (R11, the Files
    panel's Promote), merged here under the lock like `pin`, so the rest of
    the template comes from the document on disk. Never sent with `outputs`
    or `pin`."""
```

  and its docstring adds: "`append_output` is as narrow as `pin`: one new entry, appended under the lock."
- In `_update_agent_settings`, after `changes = …` (line 507) and before `if cmd.pin is not None:`:

```python
    if cmd.append_output is not None:
        if "outputs" in cmd.model_fields_set or cmd.pin is not None:
            raise PathError(
                "invalid_name",
                "append_output cannot be combined with an outputs edit or a pin in the same command",
            )
        name = cmd.append_output.name
        if name.casefold() in {entry.name.casefold() for entry in current.outputs}:
            raise PathError(
                "name_conflict", f"{name!r} is already in the output template of agent {cmd.agent!r}"
            )
        changes["outputs"] = [*current.outputs, cmd.append_output]
```

`backend/wocai/store/history.py`:
- Line 12: `from pathlib import Path, PurePosixPath`; line 20: `from wocai.store.paths import PathError, normalize_relpath, relpath_for_model`.
- Line 407: `_SETTINGS_WORDS = {"append_output": "output template", "budgets": "budgets", "model": "model", "outputs": "output template"}`.
- Before `describe`:

```python
IMPORT_NAMES_SHOWN = 5
"""The most names an import's summary lists; the rest are counted."""


def _import_summary(cmd, result) -> str:
    """The summary `imported a, b into files/x`, plus ` from project <source>`. A dropped
    folder is named once, by its top name, as it was written."""
    into = normalize_relpath(cmd.into).as_posix()
    tops = list(
        dict.fromkeys(PurePosixPath(path).relative_to(into).parts[0] for path in result.changed_paths)
    )
    named = ", ".join(tops[:IMPORT_NAMES_SHOWN])
    if len(tops) > IMPORT_NAMES_SHOWN:
        named += f" and {len(tops) - IMPORT_NAMES_SHOWN} more"
    text = f"imported {named} into {into}"
    return f"{text} from project {cmd.source}" if cmd.source else text
```

- In the `describe` table: `"ImportFiles": lambda: _import_summary(cmd, result),` and, after `"PlaceFile"`, `"MoveFile": lambda: f"renamed {g('path')} to {g('to')}",`.

`backend/wocai/store/store.py`:
- Imports: from `wocai.store.commands` add `ImportedFile`, `ImportFiles`; add `from wocai.store.commands.files import ImportCaps`; from `wocai.store.paths` add `assert_import_source`.
- After `_first_line` (line 298):

```python
def _read_capped(root: Path, relpath: str, caps: ImportCaps) -> bytes:
    """A regular file of another project, read in blocks against the
    import's caps (R9). `confined` refuses a link at any component and
    anything that is not a regular file."""
    chunks: list[bytes] = []
    with confined.open_file(root, relpath) as handle:
        while block := handle.read(_HASH_BLOCK):
            caps.add(relpath, len(block))
            chunks.append(block)
    return b"".join(chunks)
```

- After `file_exists` (line 1059):

```python
    async def import_from_project(
        self, target: str, source: str, paths: list[str], into: str, author: Author
    ) -> CommandResult:
        """Copy files of another project into `into` of `target` (SPEC §4
        Import, R9): one `ImportFiles`, one entry. The files land flat: each
        keeps its name only. Every source path is checked by name
        (`assert_import_source`, `resolve_in_project`) and read through
        `confined`, which follows no link at any component: a link in the
        source project — out of it, into the target or inside it — is
        refused (RF2). All sources are read, against the caps, before the
        one write, so a refusal writes nothing."""
        validate_project_id(target)
        validate_project_id(source)
        if source == target:
            raise PathError(
                "import_source",
                "A project cannot import from itself. Rename the file to move it in the project.",
            )
        self.project_root(target)
        source_root = self.project_root(source)
        if not paths:
            raise PathError("invalid_name", "An import names at least one file")
        caps = ImportCaps()
        files: list[ImportedFile] = []
        for relpath in paths:
            path = normalize_relpath(relpath).as_posix()
            assert_import_source(path)
            resolve_in_project(source_root, path)
            caps.next_file(path)
            files.append(
                ImportedFile(path=PurePosixPath(path).name, content=_read_capped(source_root, path, caps))
            )
        return await self.apply(
            ImportFiles(project=target, into=into, files=files, source=source), author
        )
```

- [ ] **Step 4: Implement the routes** *(security-expert reviews this step)*

`backend/wocai/api/objects.py`: import `Field` from pydantic and `CommandResult` from `wocai.store.commands`. Lines 26-43:

```python
class MutationResponse(BaseModel):
    project: ProjectView
    node_id: str | None = None
    edge_id: str | None = None
    renamed: dict[str, str] = Field(default_factory=dict)
    """An import's written path → the path it asked for, for each file whose
    name was taken (R9). The Files panel's toast names them."""


def respond(store: ProjectStore, result: CommandResult, project_id: str) -> MutationResponse:
    return MutationResponse(
        project=store.get_project(project_id),
        node_id=result.node_id,
        edge_id=result.edge_id,
        renamed=result.renamed,
    )


async def run(store: ProjectStore, cmd: Command, author: Author, project_id: str) -> MutationResponse:
    return respond(store, await store.apply(cmd, author), project_id)
```

`backend/wocai/api/files.py`:
- Imports: `from pydantic import BaseModel`; `from wocai.api.deps import current_author, get_config, get_runs, get_store`; `from wocai.api.objects import MutationResponse, assert_no_live_run, respond, run`; `from wocai.runtime.runs import RunManager`; `from wocai.store.commands import Author, DeleteFile, ImportedFile, ImportFiles, MoveFile, WriteFile`; `from wocai.store.commands.files import ImportCaps`; `from wocai.store.paths import ASSISTANT_MEMORY, PathError, assert_import_target, normalize_relpath`.
- Lines 146-160, the upload:

```python
UPLOAD_CHUNK = 1_048_576
"""Bytes read from one upload at a time, so the caps stop a large file
before it is held whole."""


@router.post("/projects/{project_id}/files")
async def import_files(
    project_id: str,
    into: str = Form("files"),
    x: float | None = Form(None),
    y: float | None = Form(None),
    uploads: list[UploadFile] = File(...),
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """Files from this computer (SPEC §4 Import, R9). A file name may be a
    relative path, `folder/sub/name`, for a dropped folder. `x` and `y`
    together are a drop on the canvas: one Input node per file. The target
    folder is checked before a byte is read; the caps are counted while
    each upload is read."""
    if (x is None) != (y is None):
        raise PathError(
            "invalid_name", "A canvas drop sends both x and y; an import into a folder sends neither"
        )
    assert_import_target(normalize_relpath(into).as_posix())
    caps = ImportCaps()
    files: list[ImportedFile] = []
    for upload in uploads:
        name = upload.filename or "unnamed"
        caps.next_file(name)
        chunks: list[bytes] = []
        while chunk := await upload.read(UPLOAD_CHUNK):
            caps.add(name, len(chunk))
            chunks.append(chunk)
        files.append(ImportedFile(path=name, content=b"".join(chunks)))
    place = Position(x=x, y=y) if x is not None and y is not None else None
    cmd = ImportFiles(project=project_id, into=into, files=files, place=place)
    return await run(store, cmd, author, project_id)


class ImportFromProjectBody(BaseModel):
    source: str
    """The id of the other project."""
    paths: list[str]
    """Paths in `source`: files under files/, an agent's workspace/ or a
    run folder (not run.json)."""
    into: str
    """The target folder in this project."""


@router.post("/projects/{project_id}/import")
async def import_from_project(
    project_id: str,
    body: ImportFromProjectBody,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """Files of another project, copied flat into one folder (SPEC §4
    Import, R9). The source does not change."""
    result = await store.import_from_project(project_id, body.source, body.paths, body.into, author)
    return respond(store, result, project_id)


class MoveBody(BaseModel):
    path: str
    to: str


@router.post("/projects/{project_id}/move")
async def move_file(
    project_id: str,
    body: MoveBody,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """Rename or move one file (R12). Refused while a run of the agent whose
    folder holds either path is live: the run may use the file."""
    for path in (body.path, body.to):
        parts = normalize_relpath(path).parts
        if len(parts) >= 2 and parts[0] == "agents":
            assert_no_live_run(runs, project_id, parts[1])
    return await run(store, MoveFile(project=project_id, path=body.path, to=body.to), author, project_id)
```

`backend/wocai/api/config.py`, `AgentSettingsBody` (lines 39-45):

```python
class AgentSettingsBody(BaseModel):
    """`agent.json` as the settings route reads and patches it. A PATCH sets
    only the fields it carries; the rest of the file is left as it is.
    `append_output` (R11) adds one entry at the end of the output template;
    it is never sent with `outputs`, and a read gives it as null."""

    model: str | None = None
    budgets: Budgets = Budgets()
    outputs: list[OutputEntry] = []
    append_output: OutputEntry | None = None
```

`backend/wocai/main.py`, `_STATUS_FOR_CODE` (after the codes Task 2 adds, under `# Phase 9.`): `"import_target": 400,`, `"import_source": 400,`, `"import_too_large": 413,`, `"import_too_many": 413,`.

`backend/tests/test_api.py`: `MUTATING_ROUTE_COUNT` goes up by 2 (`/import`, `/move`): 46 after Task 2 (44), or 41 when this task lands before Task 2. In `test_every_route_is_reachable_through_http`, after the `/files` upload (line 303):

```python
        moved = await http.post(
            "/api/projects/walk/move", json={"path": "files/dropped.txt", "to": "files/moved.txt"}
        )
        assert moved.status_code == 200, moved.text
        assert (
            await http.post("/api/projects/walk/move", json={"path": "files/moved.txt", "to": "files/dropped.txt"})
        ).status_code == 200
        assert (await http.post("/api/projects", json={"name": "source"})).status_code == 200
        await app.state.environments.wait_idle("source")
        assert (
            await http.put("/api/projects/source/file", params={"path": "files/s.txt"}, json={"text": "s"})
        ).status_code == 200
        imported_from = await http.post(
            "/api/projects/walk/import",
            json={"source": "source", "paths": ["files/s.txt"], "into": "files"},
        )
        assert imported_from.status_code == 200, imported_from.text
```

Check that no old name is left: `grep -rn "ImportedFile(name\|_unique_name\|position=Position" backend/tests backend/wocai | grep ImportFiles` finds nothing; `grep -rn "\.unplaced" backend` is Task 3's.

- [ ] **Step 5: Regenerate the API types**

```
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```
Expected: `MutationResponse.renamed`, `AgentSettingsBody.append_output`, `ImportFromProjectBody`, `MoveBody`, the `/import` and `/move` paths, and the upload form with `into` and optional `x`, `y`. `cd frontend && npx vitest run src/api/generated.test.ts` → PASS. The frontend's upload call (`api/client.ts`, which sends `x`, `y` and `uploads`) keeps working: `into` defaults to `files`.

- [ ] **Step 6: Run the tests**

`docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_import.py tests/test_move_file.py tests/test_pin_output.py tests/test_config_api.py tests/test_file_and_graph_commands.py tests/test_undo_redo.py tests/test_api.py -q` → PASS. Then the whole backend suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` → PASS.

- [ ] **Step 7: Commit**

```
git add backend/wocai backend/tests backend/openapi.json frontend/src/api/generated.ts
git commit -m "9: import into a folder and from another project, MoveFile, append_output

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
