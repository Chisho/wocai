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


# -- names are checked before the first write (security L3) ---------------
#
# A write goes through a temp file of a fixed length, so the longest name the
# store can write is the longest a path segment may hold: 255 characters.


def made(root: Path, relpath: str, data: bytes = b"first") -> None:
    (root / relpath).parent.mkdir(parents=True, exist_ok=True)
    (root / relpath).write_bytes(data)


async def test_a_number_on_a_long_name_shortens_the_stem(store):
    root = store.project_root("demo")
    name = "x" * 252 + ".md"  # 255 characters, made by a disk edit
    made(root, f"files/{name}")
    result = await store.apply(
        ImportFiles(project="demo", files=[one("fine.txt"), one(name, b"A"), one(name, b"B")]), USER
    )
    first, second = "x" * 248 + " (2).md", "x" * 248 + " (3).md"
    assert (root / "files" / first).read_bytes() == b"A"
    assert (root / "files" / second).read_bytes() == b"B"
    assert len(first) == 255
    assert result.renamed == {f"files/{first}": f"files/{name}", f"files/{second}": f"files/{name}"}
    assert (root / "files" / name).read_bytes() == b"first"


async def test_a_dropped_folder_with_a_long_name_shortens_its_number_too(store):
    root = store.project_root("demo")
    folder = "d" * 255
    (root / "files" / folder).mkdir()
    await store.apply(ImportFiles(project="demo", files=[one(f"{folder}/a.txt", b"a")]), USER)
    assert (root / "files" / ("d" * 251 + " (2)") / "a.txt").read_bytes() == b"a"


async def test_a_name_that_cannot_take_a_number_is_refused_before_any_write(store):
    root = store.project_root("demo")
    name = "a." + "e" * 253  # 255 characters; its extension leaves no room for " (2)"
    made(root, f"files/{name}")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(ImportFiles(project="demo", files=[one("first.txt"), one(name)]), USER)
    assert exc.value.code == "invalid_name"
    assert names(root / "files") == [name]
    assert len(store.history("demo").entries) == before


async def test_a_name_of_255_characters_is_written_and_one_of_256_is_refused_before_any_write(store):
    root = store.project_root("demo")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(
            ImportFiles(project="demo", files=[one("first.txt"), one("y" * 256)]), USER
        )
    assert exc.value.code == "invalid_name"
    assert names(root / "files") == []
    assert len(store.history("demo").entries) == before
    await store.apply(ImportFiles(project="demo", files=[one("y" * 255, b"Y")]), USER)
    assert (root / "files" / ("y" * 255)).read_bytes() == b"Y"
    assert names(root / "files") == ["y" * 255]


async def test_names_that_differ_only_in_case_are_numbered_in_one_drop(store):
    root = store.project_root("demo")
    result = await store.apply(
        ImportFiles(
            project="demo",
            files=[
                one("A.txt", b"1"),
                one("a.txt", b"2"),
                one("Data/x.csv", b"3"),
                one("data/y.csv", b"4"),
                one("DATA/z.csv", b"5"),
            ],
        ),
        USER,
    )
    assert (root / "files" / "A.txt").read_bytes() == b"1"
    assert (root / "files" / "a (2).txt").read_bytes() == b"2"
    # One dropped folder, however its name is spelled: the first spelling wins.
    assert sorted(path.name for path in (root / "files" / "Data").iterdir()) == [
        "x.csv", "y.csv", "z.csv"
    ]
    assert "files/a (2).txt" in result.renamed


async def test_a_second_file_with_a_bad_name_leaves_no_file_and_no_entry(store):
    root = store.project_root("demo")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(ImportFiles(project="demo", files=[one("first.txt"), one("sec:ond.txt")]), USER)
    assert exc.value.code == "invalid_name"
    assert names(root / "files") == []
    assert len(store.history("demo").entries) == before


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


async def test_a_path_that_differs_only_in_case_is_the_same_path_twice(store):
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(
            ImportFiles(project="demo", files=[one("data/a.csv"), one("Data/A.csv")]), USER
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
