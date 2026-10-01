### Task 3: Read routes — file marks, listing, index, range read, thumbnail cache

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D1 (every commit green: the frontend edit for the removed `unplaced` field, until Task 9).

Contract note: `FileRange` gets one more field, `end: int` — the offset where the next read starts. `offset` and `size` stay as the contract gives them. The client cannot compute the next offset from `text`: a byte that is not UTF-8 becomes U+FFFD (3 bytes in the text, 1 byte in the file), and an incomplete character at the end of a read is left for the next read. Task 10's `useRunLogTail` reads from `end`.
Contract note: `list_folder` accepts only paths under `files/`, `agents/` and `environment/` (R13 enforced on the server), the same set as `file_index`'s roots. The project root, `history/`, `assistant/` and `canvas.json` give `invalid_name`.
Contract note: two helpers are added to `store/confined.py` — `scan(root, relpath)` (the children with their `lstat`, through one descriptor) and `walk_files_capped(root, relpath, *, limit, skip)` (a walk that stops at the cap). Neither opens a path by name or follows a link.

**Agent:** backend-developer.

**Security review (security-expert):** Step 3 (`is_store_owned`, `_scoped`, `confined.scan`, `confined.walk_files_capped`, `read_range`) and Step 4 (the `/raw` cache header with `v`).

**Files:**
- Modify: `backend/wocai/store/paths.py:165` (add `is_store_owned` after `assert_writable`)
- Modify: `backend/wocai/store/confined.py:28` (import `Callable`), `:174-182` (`_scan` → `_scan_stat`, add `scan`), `:243-245` (add `walk_files_capped` after `walk_files`)
- Modify: `backend/wocai/store/store.py:71-79` (imports from `mirror` and `paths`), `:204-217` (`ProjectView`; new constants, models and helpers after `FileContent`), `:466` (`_latest_run_ids` docstring), `:534, 549-562` (`get_project`), `:626-677` (`_unplaced` → `_not_on_canvas`, `_not_declared`), `:1043` (`list_script_made` docstring); new methods `list_folder`, `file_index`, `read_range` after `walk_dir` (`:1035`)
- Modify: `backend/wocai/api/files.py:3, 12` (imports), `:100-143` (`/raw` with `v`); new routes after `list_dir` (`:67`)
- Modify (the words "unplaced" and "tray"): `backend/wocai/assistant/tools.py:549, 560-563`; `backend/wocai/assistant/prompt.py:103-107`; `backend/wocai/runtime/runs.py:328-329`; `backend/wocai/store/commands/canvas.py:3, 51-52, 169-170`; `backend/wocai/store/commands/disk.py:85`; `backend/wocai/store/commands/agents.py:348`
- Modify (callers of `ProjectView.unplaced`, found with `grep -rn -i unplaced backend`): `backend/tests/test_api.py:45`; `backend/tests/test_assistant_placement.py:20`; `backend/tests/test_wiring.py:40`; `backend/tests/test_assistant_prompt.py:17, 101`; `backend/tests/test_file_and_graph_commands.py:290`; `backend/tests/test_phase2_integration.py:172-185`; `backend/tests/test_pin_output.py:89-90`; `backend/tests/test_place_file.py:40`; `backend/tests/test_read_model.py:70-82, 487-570`; `backend/tests/test_run_store.py:213-229`; `backend/tests/test_watcher.py:92-94`; `backend/tests/test_object_commands.py:506`
- Test: `backend/tests/test_file_routes.py` (new), `backend/tests/test_store_views.py` (new)
- Generated: `backend/openapi.json`, `frontend/src/api/generated.ts`

**Interfaces:**
- Consumes: `confined` (`_open_folder`, `_parts`, `_open_at`, `_kind`, `open_file`, `listdir`, `walk_files`), `mirror.is_temp_path`, `resolve_in_project`, `normalize_relpath`, `ASSISTANT_MEMORY`, `_STORE_OWNED`.
- Produces: `ProjectView.not_on_canvas: list[str]` and `ProjectView.not_declared: list[str]` (no `unplaced`); `ProjectStore._not_on_canvas` and `ProjectStore._not_declared` (no `_unplaced`); `get_canvas` gives `not_on_canvas` and `not_declared`; `store.INDEX_MAX_ENTRIES = 5_000`, `store.RANGE_MAX_BYTES = 262_144`, `store.SCOPE_ROOTS = ("files", "agents", "environment")`; `ListingEntry`, `FolderListing`, `FileIndex`, `FileRange` (with `end`, see the contract note); `ProjectStore.list_folder(project_id, relpath) -> FolderListing`, `ProjectStore.file_index(project_id, root) -> FileIndex`, `ProjectStore.read_range(project_id, relpath, offset, length=RANGE_MAX_BYTES) -> FileRange`; `paths.is_store_owned(relpath) -> bool`; `GET /projects/{p}/listing?path=`, `GET /projects/{p}/index?root=`, `GET /projects/{p}/file/range?path=&offset=&length=`; `GET /projects/{p}/raw` takes `v: str | None` (with `v`: `Cache-Control: private, max-age=300`; without: `no-store`). `GET /dir` stays.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_store_views.py` (new):

```python
"""Phase 9 Task 3: the project view's two lists (SPEC §4, the Files panel's
marks) — "Not on canvas" (a file under files/ that no node shows) and "Not
declared" (a file of an agent's latest run of each kind that nothing
declares)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.run_fixtures import make_run
from wocai.store.canvas import Canvas, Node, Position, write_canvas
from wocai.store.commands import Author, CreateAgent, CreateProject, UpdateAgentSettings
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def demo(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


@pytest.fixture
async def agent(demo: ProjectStore) -> None:
    await demo.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await demo.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "report.md"}]), USER
    )


async def test_a_file_in_files_that_no_node_shows_is_not_on_canvas_only(demo):
    root = demo.project_root("demo")
    (root / "files" / "placed.txt").write_text("a", encoding="utf-8")
    (root / "files" / "loose.txt").write_text("b", encoding="utf-8")
    (root / "files" / "deep").mkdir()
    (root / "files" / "deep" / "x.txt").write_text("c", encoding="utf-8")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/placed.txt")]))
    view = demo.get_project("demo")
    assert view.not_on_canvas == ["files/deep/x.txt", "files/loose.txt"]
    assert view.not_declared == []


async def test_an_undeclared_file_of_the_latest_run_is_not_declared_only(demo, agent):
    await make_run(
        demo, "r1", {"report.md": "one", "items.csv": "a", "scratch.py": "x"}, declared=("items.csv",)
    )
    view = demo.get_project("demo")
    assert view.not_declared == ["agents/extractor/runs/r1/scratch.py"]
    assert view.not_on_canvas == []


async def test_a_temp_name_is_in_neither_list(demo, agent):
    root = demo.project_root("demo")
    (root / "files" / ".notes.md.tmp").write_text("x", encoding="utf-8")
    (root / "files" / "draft.md~").write_text("x", encoding="utf-8")
    await make_run(demo, "r1", {"report.md": "one", "half.csv.tmp": "x"})
    view = demo.get_project("demo")
    assert view.not_on_canvas == []
    assert view.not_declared == []


async def test_the_view_has_no_unplaced_field(demo):
    assert "unplaced" not in demo.get_project("demo").model_dump()
```

`backend/tests/test_file_routes.py` (new):

```python
"""Phase 9 Task 3: the Files panel's read routes — a folder listing, the file
index of a scope, a range read — and the thumbnail cache of /raw (R10, R13).
Every route hides and refuses store-owned paths and follows no link."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

from wocai.main import create_app
from wocai.store import store as store_module

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
posix_only = pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")


@pytest.fixture
async def http(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        yield client


def project(tmp_path: Path) -> Path:
    return tmp_path / "projects" / "demo"


def put(root: Path, relpath: str, data: bytes) -> None:
    (root / relpath).parent.mkdir(parents=True, exist_ok=True)
    (root / relpath).write_bytes(data)


# -- listing ------------------------------------------------------------


async def test_a_listing_gives_files_and_folders_with_their_facts(http, tmp_path):
    root = project(tmp_path)
    put(root, "files/notes.md", b"hello")
    put(root, "files/data/a.csv", b"a")
    put(root, "files/data/.a.csv.tmp", b"x")
    put(root, "files/.notes.md.swp", b"x")
    response = await http.get("/api/projects/demo/listing", params={"path": "files"})
    assert response.status_code == 200, response.text
    listing = response.json()
    assert listing["path"] == "files"
    by_name = {entry["name"]: entry for entry in listing["entries"]}
    assert set(by_name) == {"notes.md", "data"}
    notes = by_name["notes.md"]
    assert (notes["path"], notes["kind"], notes["size"], notes["items"]) == ("files/notes.md", "file", 5, None)
    assert notes["modified_at"].endswith("Z") and "T" in notes["modified_at"]
    data = by_name["data"]
    assert (data["path"], data["kind"], data["size"], data["items"]) == ("files/data", "dir", None, 1)


async def test_a_listing_of_a_workflow_folder_and_of_environment(http, tmp_path):
    root = project(tmp_path)
    put(root, "agents/extractor/workspace/tool.py", b"print(1)\n")
    agents = (await http.get("/api/projects/demo/listing", params={"path": "agents/extractor"})).json()
    assert [entry["name"] for entry in agents["entries"]] == ["workspace"]
    env = (await http.get("/api/projects/demo/listing", params={"path": "environment"})).json()
    assert "requirements.in" in [entry["name"] for entry in env["entries"]]


@pytest.mark.parametrize(
    "path, code",
    [
        (".", "invalid_name"),
        ("", "invalid_name"),
        ("history", "invalid_name"),
        ("assistant", "invalid_name"),
        ("canvas.json", "invalid_name"),
        ("files/../history", "invalid_name"),
        ("/etc", "path_outside_project"),
    ],
)
async def test_a_listing_outside_the_two_scopes_is_refused(http, path, code):
    response = await http.get("/api/projects/demo/listing", params={"path": path})
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == code


async def test_a_listing_of_a_file_or_a_missing_folder_is_404(http, tmp_path):
    put(project(tmp_path), "files/a.txt", b"a")
    for path in ("files/a.txt", "files/nope"):
        response = await http.get("/api/projects/demo/listing", params={"path": path})
        assert response.status_code == 404, path


@posix_only
async def test_a_link_is_not_listed_and_not_entered(http, tmp_path):
    root = project(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    os.symlink(outside, root / "files" / "out")
    os.symlink(root / "canvas.json", root / "files" / "canvas-link.json")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert listing["entries"] == []
    entered = await http.get("/api/projects/demo/listing", params={"path": "files/out"})
    assert entered.status_code == 400
    assert entered.json()["error"]["code"] == "path_outside_project"


# -- index --------------------------------------------------------------


async def test_the_index_lists_every_file_of_a_scope_sorted(http, tmp_path):
    root = project(tmp_path)
    for relpath in ("files/b.txt", "files/a/z.txt", "files/a/y.txt", "files/a/.y.txt.tmp"):
        put(root, relpath, b"x")
    body = (await http.get("/api/projects/demo/index", params={"root": "files"})).json()
    assert body == {
        "root": "files",
        "paths": ["files/a/y.txt", "files/a/z.txt", "files/b.txt"],
        "truncated": False,
    }


async def test_the_index_stops_at_its_cap(http, tmp_path, monkeypatch):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 2)
    root = project(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt"):
        put(root, f"files/{name}", b"x")
    body = (await http.get("/api/projects/demo/index", params={"root": "files"})).json()
    assert len(body["paths"]) == 2 and body["truncated"] is True


@pytest.mark.parametrize("root", ["history", "assistant", ".", "files/a", "canvas.json"])
async def test_the_index_refuses_a_root_that_is_not_a_scope_root(http, root):
    response = await http.get("/api/projects/demo/index", params={"root": root})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_name"


@posix_only
async def test_the_index_does_not_follow_a_link(http, tmp_path):
    root = project(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    os.symlink(outside, root / "files" / "out")
    put(root, "files/real.txt", b"r")
    body = (await http.get("/api/projects/demo/index", params={"root": "files"})).json()
    assert body["paths"] == ["files/real.txt"]


# -- range read ---------------------------------------------------------


async def test_a_range_read_from_an_offset_and_from_the_end(http, tmp_path):
    put(project(tmp_path), "files/log.txt", b"0123456789")
    url = "/api/projects/demo/file/range"
    head = (await http.get(url, params={"path": "files/log.txt", "offset": 0, "length": 4})).json()
    assert head == {"path": "files/log.txt", "offset": 0, "size": 10, "text": "0123", "end": 4}
    tail = (await http.get(url, params={"path": "files/log.txt", "offset": -3})).json()
    assert (tail["offset"], tail["text"], tail["end"]) == (7, "789", 10)
    past = (await http.get(url, params={"path": "files/log.txt", "offset": 50})).json()
    assert (past["offset"], past["text"], past["end"], past["size"]) == (10, "", 10, 10)


async def test_a_range_read_starts_and_ends_on_whole_characters(http, tmp_path):
    put(project(tmp_path), "files/u.txt", "aé€".encode("utf-8"))  # 1 + 2 + 3 bytes
    url = "/api/projects/demo/file/range"
    first = (await http.get(url, params={"path": "files/u.txt", "offset": 0, "length": 4})).json()
    assert (first["text"], first["end"]) == ("aé", 3)
    second = (await http.get(url, params={"path": "files/u.txt", "offset": first["end"]})).json()
    assert (second["offset"], second["text"], second["end"]) == (3, "€", 6)
    tail = (await http.get(url, params={"path": "files/u.txt", "offset": -4})).json()
    assert (tail["offset"], tail["text"]) == (3, "€")


async def test_bytes_that_are_not_utf8_read_as_replacement_characters(http, tmp_path):
    put(project(tmp_path), "files/bin.dat", b"ab\xffcd")
    body = (await http.get("/api/projects/demo/file/range", params={"path": "files/bin.dat"})).json()
    assert body["text"] == "ab�cd" and body["end"] == 5


@pytest.mark.parametrize(
    "path", ["canvas.json", "CANVAS.JSON", "history/log.jsonl", "assistant/transcript.jsonl"]
)
async def test_a_range_read_of_a_store_owned_file_is_refused(http, path):
    response = await http.get("/api/projects/demo/file/range", params={"path": path})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "store_owned"


async def test_the_memory_file_can_be_read_by_range(http):
    await http.put(
        "/api/projects/demo/file", params={"path": "assistant/memory.md"}, json={"text": "# m\n"}
    )
    body = (await http.get("/api/projects/demo/file/range", params={"path": "assistant/memory.md"})).json()
    assert body["text"] == "# m\n"


async def test_a_length_over_the_cap_is_refused(http, tmp_path):
    put(project(tmp_path), "files/a.txt", b"a")
    response = await http.get(
        "/api/projects/demo/file/range",
        params={"path": "files/a.txt", "length": store_module.RANGE_MAX_BYTES + 1},
    )
    assert response.status_code == 422


@posix_only
async def test_a_range_read_through_a_link_is_refused(http, tmp_path):
    root = project(tmp_path)
    put(root, "files/real.txt", b"r")
    os.symlink(root / "files" / "real.txt", root / "files" / "link.txt")
    response = await http.get("/api/projects/demo/file/range", params={"path": "files/link.txt"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "path_outside_project"


# -- thumbnails (R10) ---------------------------------------------------


async def test_the_raw_route_lets_the_browser_keep_an_image_only_with_a_version(http):
    imported = await http.post(
        "/api/projects/demo/files",
        data={"x": "0", "y": "0"},
        files={"uploads": ("pic.png", PNG, "application/octet-stream")},
    )
    assert imported.status_code == 200, imported.text
    plain = await http.get("/api/projects/demo/raw", params={"path": "files/pic.png"})
    assert plain.headers["cache-control"] == "no-store"
    versioned = await http.get(
        "/api/projects/demo/raw", params={"path": "files/pic.png", "v": "2026-10-01T10:00:00.000000Z"}
    )
    assert versioned.status_code == 200
    assert versioned.headers["cache-control"] == "private, max-age=300"
    assert versioned.content == PNG
```

Update the callers of `unplaced` so that they state the new behavior (they fail now on the missing field, and pass after Step 3):
- `tests/test_api.py:45`: `assert view == {"id": "demo", "canvas": {"nodes": [], "edges": []}, "not_on_canvas": [], "not_declared": []}`.
- `tests/test_assistant_placement.py:20` and `tests/test_wiring.py:40`: `ProjectView(..., not_on_canvas=[], not_declared=[])`.
- `tests/test_assistant_prompt.py:17`: the `SNAPSHOT` key `"unplaced": []` becomes `"not_on_canvas": [], "not_declared": []`; line 101: `assert "Not declared" in system`.
- `tests/test_file_and_graph_commands.py:290` and `tests/test_watcher.py:94`: `.not_on_canvas`; the comment at `tests/test_watcher.py:92`: "`not_on_canvas` reads disk and is true at once; the entry is what the watcher adds."
- `tests/test_place_file.py:40`: `view = store.get_project("demo")` and `assert path not in view.not_on_canvas + view.not_declared` (a placed workspace script is in neither list).
- `tests/test_pin_output.py:89-90`: comment "A template name is shown by its Output, never as Not declared (D5)."; `.not_declared`.
- `tests/test_phase2_integration.py:172-185`: comment "…is Not declared in the Files panel, so nothing that happened is hidden."; `view["not_declared"]` twice.
- `tests/test_run_store.py:213-229`: the test becomes `test_a_runs_undeclared_files_are_listed_as_not_declared`, with `not_declared = store.get_project("demo").not_declared` and the three asserts on it.
- `tests/test_read_model.py`: `test_files_with_no_node_are_reported_as_unplaced` → `test_files_with_no_node_are_not_on_canvas` (`.not_on_canvas`); `test_unplaced_scanning_reaches_into_subfolders` → `test_not_on_canvas_reaches_into_subfolders` (`.not_on_canvas`); `test_the_tray_lists_only_what_nothing_on_the_canvas_shows` → `test_not_declared_lists_only_what_nothing_on_the_canvas_shows`; `test_a_file_an_output_resolves_to_never_shows_in_the_tray` → `test_a_file_an_output_resolves_to_is_never_not_declared`; `test_the_tray_lists_the_latest_run_of_each_kind` → `test_not_declared_lists_the_latest_run_of_each_kind`; `test_the_tray_shows_only_the_newest_run_of_one_kind` → `test_not_declared_shows_only_the_newest_run_of_one_kind`; `test_an_agent_run_may_leave_its_own_stdout_txt_in_the_tray` → `test_an_agent_runs_own_stdout_txt_is_not_declared`; lines 497, 506, 527-531, 537, 542, 556 and 570 read `.not_declared`; the section comment at line 509 becomes "Outputs and the Not declared list know the run's kind"; the docstrings at 488-490 and 546-547 say "the Not declared list" where they say "the tray".
- `tests/test_object_commands.py:506`: "a node path no set comparison in _not_on_canvas and no prefix match in".

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_store_views.py tests/test_file_routes.py tests/test_read_model.py -q`
Expected: FAIL — `AttributeError: 'ProjectView' object has no attribute 'not_on_canvas'`; the `/listing`, `/index` and `/file/range` calls get 404; `cache-control` is `no-store` with `v`.

- [ ] **Step 3: Implement the store** *(security-expert reviews this step)*

`backend/wocai/store/paths.py`, after `assert_writable`:

```python
def is_store_owned(relpath: str) -> bool:
    """True for a path the store owns: canvas.json and its temp file,
    history/**, assistant/** except the memory file. A check by name,
    case-folded as `assert_writable`'s first gate is: the Files panel's
    listing, index and range read hide and refuse these (Phase 9). The read
    itself then goes through `confined`, which follows no link."""
    relative = normalize_relpath(relpath)
    if not relative.parts or relative.as_posix().casefold() == ASSISTANT_MEMORY:
        return False
    return relative.parts[0].casefold() in _STORE_OWNED
```

`backend/wocai/store/confined.py`: line 28 becomes `from typing import BinaryIO, Callable, Iterator, Literal`. Lines 174-182 (`_scan`) are replaced; `listdir` stays as it is:

```python
def scan(root: Path, relpath: str) -> list[tuple[str, Kind, os.stat_result]]:
    """A folder's direct children, sorted by name, each with its kind and
    its own stat — never the stat of what a link points at."""
    fd = _open_folder(root, _parts(root, relpath), relpath)
    try:
        return _scan_stat(fd)
    finally:
        os.close(fd)


def _scan_stat(fd: int) -> list[tuple[str, Kind, os.stat_result]]:
    found: list[tuple[str, Kind, os.stat_result]] = []
    with os.scandir(fd) as entries:
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue  # gone between the listing and the stat
            found.append((entry.name, _kind(info.st_mode), info))
    return sorted(found, key=lambda item: item[0])


def _scan(fd: int) -> list[tuple[str, Kind]]:
    return [(name, what) for name, what, _ in _scan_stat(fd)]
```

After `walk_files` (line 245):

```python
def walk_files_capped(
    root: Path, relpath: str, *, limit: int, skip: Callable[[str], bool]
) -> tuple[list[str], bool]:
    """The regular files below `relpath`, project-relative, sorted, at most
    `limit`; the flag says there are more. A path for which `skip` is true
    is left out and, for a folder, not entered. The walk stops at the first
    file past the limit, so a run folder of a million files costs `limit`
    entries. A link is never entered; a folder that turns into a link or
    goes away during the walk is not entered."""
    top = normalize_relpath(relpath).as_posix()
    fd = _open_folder(root, _parts(root, relpath), relpath)
    found: list[str] = []
    try:
        more = _walk_capped(fd, top, found, limit, skip)
    finally:
        os.close(fd)
    return sorted(found), more


def _walk_capped(
    fd: int, prefix: str, found: list[str], limit: int, skip: Callable[[str], bool]
) -> bool:
    for name, what in _scan(fd):
        rel = name if prefix == "." else f"{prefix}/{name}"
        if skip(rel):
            continue
        if what == "file":
            if len(found) == limit:
                return True
            found.append(rel)
        elif what == "dir":
            try:
                child = _open_at(fd, name, _DIR, rel)
            except (PathError, FileNotFoundError, NotADirectoryError):
                continue
            try:
                if _walk_capped(child, rel, found, limit, skip):
                    return True
            finally:
                os.close(child)
    return False
```

`backend/wocai/store/store.py`:
- Imports: `codecs`, `os` and `datetime, timezone` are already there. Line 71 becomes `from wocai.store.mirror import Mirror, is_temp_path`; the import from `wocai.store.paths` (lines 72-79) adds `is_store_owned`.
- Lines 204-207, `ProjectView`, and after `FileContent` (line 217) the new constants, shapes and helpers:

```python
class ProjectView(BaseModel):
    id: str
    canvas: CanvasView
    not_on_canvas: list[str]
    """Files under files/ that no node shows — the Files panel's "Not on
    canvas" mark and filter (SPEC §4)."""
    not_declared: list[str]
    """Files of each agent's latest run of each kind that neither the output
    template nor a stage declared — the "Not declared" mark (SPEC §4)."""
```

```python
INDEX_MAX_ENTRIES = 5_000
"""The most paths one `file_index` gives (the `@` list, the search)."""
RANGE_MAX_BYTES = 262_144
"""The most bytes one `read_range` gives: the Console's first load, a
thumbnail's head, each next read of a log."""
SCOPE_ROOTS = ("files", "agents", "environment")
"""The top folders of the Files panel's two scopes (SPEC §4, R13): Inputs
is files/; Workflow is agents/ and environment/. Nothing else is listed or
indexed."""


class ListingEntry(BaseModel):
    name: str
    path: str
    kind: Literal["file", "dir"]
    size: int | None
    """Files only, in bytes."""
    modified_at: str
    """ISO 8601, UTC, to the microsecond: the thumbnail URL's `v` (R10), so
    each write gives a new value."""
    items: int | None
    """Folders only: how many entries the listing of that folder gives."""


class FolderListing(BaseModel):
    path: str
    entries: list[ListingEntry]


class FileIndex(BaseModel):
    root: str
    paths: list[str]
    """Files only, project-relative, sorted."""
    truncated: bool


class FileRange(BaseModel):
    path: str
    offset: int
    """Where `text` starts in the file, in bytes."""
    size: int
    """The file's size now. Smaller than the caller's last `end`: the file
    became shorter, so read it again from the start."""
    text: str
    """UTF-8, from a whole character to a whole character. A byte that is
    not UTF-8 is U+FFFD."""
    end: int
    """Where the next read starts: `offset` plus the bytes `text` used."""


_CONTINUATION = range(0x80, 0xC0)
"""The bytes that continue a UTF-8 character and never start one."""


def _iso(ns: int) -> str:
    return (
        datetime.fromtimestamp(ns / 1e9, timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _shown(relpath: str) -> bool:
    """A name the Files panel shows: not store-owned, not a temp name."""
    return not is_store_owned(relpath) and not is_temp_path(relpath)


def _scoped(relpath: str) -> str:
    """`relpath`, normalized, when it is in one of the two scopes."""
    path = normalize_relpath(relpath).as_posix()
    parts = PurePosixPath(path).parts
    if not parts or parts[0] not in SCOPE_ROOTS or is_store_owned(path):
        raise PathError(
            "invalid_name",
            f"{relpath!r} is outside the Inputs and Workflow scopes: files/, agents/ and environment/",
        )
    return path


def _decode_whole(data: bytes) -> tuple[str, int]:
    """`data` as UTF-8 up to the last whole character, and the count of
    bytes that text used. An incomplete character at the end is left for
    the next read; a byte that is not UTF-8 becomes U+FFFD."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    text = decoder.decode(data, final=False)
    pending, _ = decoder.getstate()
    return text, len(data) - len(pending)
```

- `get_project`: the comment at line 534 becomes "every unpinned Output and `not_declared` ask the same question of it"; lines 549-562, the return:

```python
        return ProjectView(
            id=project_id,
            canvas=CanvasView(
                nodes=nodes,
                edges=[
                    EdgeView(
                        **edge.model_dump(),
                        status="ok" if edge.source in ids and edge.target in ids else "missing",
                    )
                    for edge in canvas.edges
                ],
            ),
            not_on_canvas=self._not_on_canvas(root, canvas),
            not_declared=self._not_declared(root, canvas, templates, runs, nodes),
        )
```

- Lines 626-677: `_unplaced` is replaced by:

```python
    def _not_on_canvas(self, root: Path, canvas: Canvas) -> list[str]:
        """Files under files/ that no node shows (SPEC §4, "Not on canvas"):
        a file the user copied in by hand, a folder dropped in whole, a
        file whose node was removed. A temp name is not listed."""
        if not confined.is_dir(root, "files"):
            return []
        shown = {node.path for node in canvas.nodes}
        return sorted(
            path
            for path in confined.walk_files(root, "files")
            if path not in shown and not is_temp_path(path)
        )

    def _not_declared(
        self,
        root: Path,
        canvas: Canvas,
        templates: dict[str, list[OutputEntry]],
        runs: dict[str, dict[str, RunState]],
        views: list[NodeView],
    ) -> list[str]:
        """Files of a run that nothing on the canvas shows (SPEC §4, "Not
        declared"; D5): what the latest run of each agent produced that is
        neither a name of the output template nor declared by a stage
        (`finish_stage`) — both of those are shown already, on an Output
        and on a stage row — minus the runtime's own records and minus
        whatever an Output resolves to. Without it, what a run left
        undeclared would sit on disk invisible in the app, which is "the
        canvas never lies" failing in the quiet direction.

        Only the LATEST run of each kind per agent, deliberately: the newest
        agent run and the newest script run (Phase 8C), so a script run does
        not hide what the agent run before it left. Every run of every agent
        would grow without bound and bury today's work under last week's,
        and older runs are reachable from the Runs panel. A script run's
        stdout.txt and stderr.txt are the runtime's record of the script and
        stay out, as RUNTIME_OWNED does. A temp name is not listed.
        """
        found: list[str] = []
        for slug, template in templates.items():
            agent_runs = runs.get(slug, {})
            names = {entry.name for entry in template}
            for latest in _latest_run_ids(root, slug, agent_runs):
                state = agent_runs.get(latest)
                declared = {path for stage in state.stages for path in stage.outputs} if state else set()
                hidden = RUNTIME_OWNED | (
                    SCRIPT_STREAM_FILES if state is not None and state.kind == "script" else set()
                )
                folder = run_dir(slug, latest)
                found += [
                    f"{folder}/{name}"
                    for name, what in confined.listdir(root, folder)
                    if what == "file"
                    and name not in hidden
                    and name not in names
                    and f"{folder}/{name}" not in declared
                ]
        shown = {node.path for node in canvas.nodes} | {
            view.resolved_path for view in views if view.resolved_path is not None
        }
        return sorted(path for path in found if path not in shown and not is_temp_path(path))
```

- Line 466 (`_latest_run_ids` docstring): "…it is the agent run that is starting, and `not_declared` lists what it has made so far…". Line 1043 (`list_script_made` docstring): "…— what `not_declared` counts."
- After `walk_dir` (line 1035):

```python
    def list_folder(self, project_id: str, relpath: str) -> FolderListing:
        """One folder of the Files panel (SPEC §4, R13): its direct
        children, files and folders only, in the Inputs and Workflow scopes.
        A link is not listed and never entered; a store-owned name and a
        temp name are not listed. A folder's `items` counts what its own
        listing gives."""
        root = self.project_root(project_id)
        folder = _scoped(relpath)
        resolve_in_project(root, folder)
        if not confined.is_dir(root, folder):
            raise PathError("not_found", f"{folder!r} is not a folder in this project")
        entries: list[ListingEntry] = []
        for name, what, found in confined.scan(root, folder):
            path = f"{folder}/{name}"
            if what not in ("file", "dir") or not _shown(path):
                continue
            items = None
            if what == "dir":
                try:
                    items = sum(
                        1
                        for child, kind in confined.listdir(root, path)
                        if kind in ("file", "dir") and _shown(f"{path}/{child}")
                    )
                except (PathError, FileNotFoundError, NotADirectoryError):
                    continue  # it became a link or went away after the scan
            entries.append(
                ListingEntry(
                    name=name,
                    path=path,
                    kind=what,
                    size=found.st_size if what == "file" else None,
                    modified_at=_iso(found.st_mtime_ns),
                    items=items,
                )
            )
        return FolderListing(path=folder, entries=entries)

    def file_index(self, project_id: str, root: str) -> FileIndex:
        """Every file below one scope root (the `@` list, the Files panel's
        search), project-relative and sorted, at most INDEX_MAX_ENTRIES. A
        link is never entered; store-owned and temp names are left out."""
        if root not in SCOPE_ROOTS:
            raise PathError(
                "invalid_name", f"{root!r} is not an index root: use files, agents or environment"
            )
        project = self.project_root(project_id)
        if not confined.is_dir(project, root):
            raise PathError("not_found", f"{root}/ is not a folder in this project")
        paths, truncated = confined.walk_files_capped(
            project, root, limit=INDEX_MAX_ENTRIES, skip=lambda rel: not _shown(rel)
        )
        return FileIndex(root=root, paths=paths, truncated=truncated)

    def read_range(
        self, project_id: str, relpath: str, offset: int, length: int = RANGE_MAX_BYTES
    ) -> FileRange:
        """A part of a file as text (the Console, R8; a thumbnail's head,
        R10). `offset` below 0 reads the last -offset bytes (at most the
        cap); `length` is capped at RANGE_MAX_BYTES. The text starts and
        ends on whole UTF-8 characters, and `end` says where the next read
        starts. A store-owned path is refused; `confined` follows no link
        and opens only a regular file."""
        root = self.project_root(project_id)
        path = normalize_relpath(relpath).as_posix()
        if is_store_owned(path):
            raise PathError(
                "store_owned", f"{path!r} is managed by the project store and is not read here"
            )
        resolve_in_project(root, path)
        # 4 bytes at least: one whole character always fits.
        want = max(4, min(length, RANGE_MAX_BYTES))
        with confined.open_file(root, path) as handle:
            size = os.fstat(handle.fileno()).st_size
            start = max(0, size - min(-offset, want)) if offset < 0 else min(offset, size)
            handle.seek(start)
            data = handle.read(want)
        skip = 0
        if start > 0:
            while skip < min(3, len(data)) and data[skip] in _CONTINUATION:
                skip += 1
        text, used = _decode_whole(data[skip:])
        return FileRange(
            path=path, offset=start + skip, size=size, text=text, end=start + skip + used
        )
```

- [ ] **Step 4: Implement the routes and the wording** *(security-expert reviews the `/raw` change)*

`backend/wocai/api/files.py`: line 3 imports `Query` too; line 12 imports `FileIndex, FileRange, FolderListing, RANGE_MAX_BYTES` from `wocai.store.store`. After `list_dir` (line 67):

```python
@router.get("/projects/{project_id}/listing")
def list_folder(
    project_id: str, path: str, store: ProjectStore = Depends(get_store)
) -> FolderListing:
    """One folder of the Files panel (SPEC §4). Only folders under files/,
    agents/ and environment/; links, store-owned and temp names are not
    listed. Plain `def`: the scan runs in the thread pool."""
    return store.list_folder(project_id, path)


@router.get("/projects/{project_id}/index")
def file_index(project_id: str, root: str, store: ProjectStore = Depends(get_store)) -> FileIndex:
    """Every file below `root` (files, agents or environment), sorted and
    capped — the `@` list and the Files panel's search."""
    return store.file_index(project_id, root)


@router.get("/projects/{project_id}/file/range")
def read_range(
    project_id: str,
    path: str,
    offset: int = 0,
    length: int = Query(RANGE_MAX_BYTES, ge=1, le=RANGE_MAX_BYTES),
    store: ProjectStore = Depends(get_store),
) -> FileRange:
    """A part of a file as text: the Console's tail of run.log (R8), the
    head of a text thumbnail (R10). A negative `offset` counts from the
    end. The next read starts at the answer's `end`."""
    return store.read_range(project_id, path, offset, length)
```

`read_raw_file` (lines 115-143): the signature becomes `def read_raw_file(project_id: str, path: str, v: str | None = None, store: ProjectStore = Depends(get_store)) -> Response:`. Add to the docstring: "`v` is the file's `modified_at` from the listing (R10). With it the browser may keep the image for five minutes — a new write gives a new `v`, so a kept image is never a stale one; without it nothing is kept." The header line becomes `"Cache-Control": "private, max-age=300" if v is not None else "no-store",`.

The words "unplaced" and "tray" go (`grep -rn -i "unplaced\|tray" backend/wocai` must find nothing after this step):
- `assistant/tools.py:549`: `"not_on_canvas": view.not_on_canvas,` and `"not_declared": view.not_declared,`.
- `assistant/tools.py:560-563`: the message becomes `"Inputs are files the user drops on the canvas — ask them to drop it. A file you write under files/ shows in the Files panel as \"Not on canvas\"; the user drags it onto the canvas."`.
- `assistant/prompt.py:103-107`:

```
their own. A file a stage produces that is named in neither place stays in
the run folder, and the Files panel marks it "Not declared" instead of
showing it on the canvas — a run's scratch scripts and intermediate files
would otherwise crowd it; nothing is hidden, the run report and the Files
panel both name them. get_canvas lists these files in 'not_declared', and
the files under files/ that no node shows in 'not_on_canvas'.
```

- `runtime/runs.py:328-329`: `# run.json before the script starts: a run folder with none reads` / `# as an agent run in the Not declared list.`
- `store/commands/canvas.py:3`: "placing a file that has no node, and connecting or disconnecting an edge."; lines 51-52: `"""A node for a file that exists with no node — a drag from the Files panel onto the canvas (CR-004 delta 13). The node type follows the location."""`; lines 169-170: `# Any depth under files/ (BUG-017): the Files panel lists files/` / `# recursively, so a folder dropped in whole must be placeable file by file.`
- `store/commands/disk.py:85`: `# vanishing there changes what an Output node and the Not declared list say.`
- `store/commands/agents.py:348`: `# registry path "./root.py" — an entry that neither _not_on_canvas's set comparison`.

- [ ] **Step 5: Regenerate the API types**

```
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```
Expected: `ProjectView` has `not_on_canvas` and `not_declared` and no `unplaced`; the three new paths and `ListingEntry`, `FolderListing`, `FileIndex`, `FileRange` are in the schema; `/raw` has the `v` query. `cd frontend && npx vitest run src/api/generated.test.ts` → PASS. The frontend files that read `ProjectView.unplaced` (`store/canvasStore.ts`, `canvas/UnplacedTray.tsx`, `api/ws.test.ts`, and the test fixtures that write `unplaced: []`) belong to Task 9; name them in the task report.

- [ ] **Step 6: Run the tests**

`docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_store_views.py tests/test_file_routes.py tests/test_read_model.py tests/test_api.py tests/test_assistant_prompt.py -q` → PASS. Then the whole backend suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` → PASS.

- [ ] **Step 7: Commit**

```
git add backend/wocai backend/tests backend/openapi.json frontend/src/api/generated.ts
git commit -m "9: Files panel read routes — listing, index, range read; not_on_canvas and not_declared; /raw cache with v

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
