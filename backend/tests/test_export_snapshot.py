"""Pass 5 Task 4 (M3, L2, I2): the export zip, written under the project lock
with the key scan. The observable surface is the zip file in
the export area and the project folder on disk."""

from __future__ import annotations

import asyncio
import io
import json
import os
import stat
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from tests.transfer_fixtures import USER, demo, exported_demo_zip  # noqa: F401  (pytest fixtures)
from wocai.store import transfer_format
from wocai.store.canvas import canvas_text, read_canvas
from wocai.store.commands import WriteFile
from wocai.store.commands import files as file_commands
from wocai.store.export import ExportArea, import_warnings, plan_export, write_export
from wocai.store.keyscan import KeyScanner
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.transfer_format import ExportManifest

KEY = "sk-test-0123456789abcdefKEY"

posix_only = pytest.mark.skipif(os.name != "posix", reason="links and modes; the container run covers this")


def put(root: Path, relpath: str, content: bytes = b"x") -> None:
    target = root / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


async def export(store: ProjectStore, keys: list[str] | None = None) -> ZipFile:
    snap = await store.export_snapshot("demo", KeyScanner(keys or []), app_version="0.1.0")
    with store.exports.open(snap.name) as handle:
        return ZipFile(io.BytesIO(handle.read()))


def exports_of(store: ProjectStore) -> list[Path]:
    root = store.exports.root
    return list(root.iterdir()) if root.exists() else []


# -- the zip -------------------------------------------------------------------


async def test_the_zip_has_one_root_folder_and_the_manifest(demo):
    zf = await export(demo)
    names = zf.namelist()
    assert names[0] == "wocai-export.json"
    assert all(n.startswith("demo/") for n in names[1:])
    manifest = json.loads(zf.read("wocai-export.json"))
    assert set(manifest) == {"format", "version", "project", "exported_at", "app"}
    assert (manifest["format"], manifest["version"], manifest["project"]) == ("wocai-project", 2, "demo")
    assert manifest["app"] == "0.1.0"
    ExportManifest.model_validate(manifest)


async def test_the_canvas_goes_out_as_the_app_writes_it(demo):
    root = demo.project_root("demo")
    zf = await export(demo)
    assert zf.read("demo/canvas.json").decode("utf-8") == canvas_text(read_canvas(root))


async def test_an_agent_json_goes_out_as_the_app_writes_it_and_the_source_does_not_change(demo):
    root = demo.project_root("demo")
    settings = {
        "model": "m1",
        "budgets": {"stage_token_budget": None, "max_iterations": None},
        "outputs": [{"name": "report.md"}, {"name": "notes.md", "description": "Notes."}],
        "colour": "red",
    }
    source = (json.dumps(settings, indent=2) + "\n").encode("utf-8")
    put(root, "agents/x/agent.json", source)
    zf = await export(demo)
    out = json.loads(zf.read("demo/agents/x/agent.json"))
    assert out["outputs"] == [
        {"name": "report.md", "description": ""},
        {"name": "notes.md", "description": "Notes."},
    ]
    assert out["model"] == "m1"
    assert "colour" not in out  # an unknown field never goes out
    assert (root / "agents/x/agent.json").read_bytes() == source


async def test_files_are_0644_and_folders_0755_and_empty_folders_go_out(demo):
    zf = await export(demo)
    assert "demo/agents/x/workspace/" in zf.namelist()
    stamps = {info.date_time for info in zf.infolist()}
    assert len(stamps) == 1
    for info in zf.infolist():
        mode = info.external_attr >> 16
        if info.filename.endswith("/"):
            assert mode == 0o40755 and info.external_attr & 0x10
            assert info.file_size == 0
        else:
            assert mode == 0o100644
            assert info.compress_type == ZIP_DEFLATED


async def test_the_export_never_holds_history_assistant_runs_or_logs(demo):
    root = demo.project_root("demo")
    put(root, "files/a.txt", b"a")
    put(root, "assistant/memory.md", b"m")
    put(root, "agents/x/runs/20260101-000000/out.md", b"o")
    put(root, "environment/logs/sync.log", b"l")
    assert any((root / "history").iterdir())
    names = (await export(demo)).namelist()
    assert "demo/files/a.txt" in names
    for part in ("demo/history", "demo/assistant", "demo/agents/x/runs", "demo/environment/logs"):
        assert not any(n.startswith(part) for n in names), part


async def test_the_bytes_of_a_file_go_out_unchanged(demo):
    root = demo.project_root("demo")
    data = os.urandom(200_000)
    put(root, "agents/x/workspace/blob.bin", data)
    zf = await export(demo)
    assert zf.read("demo/agents/x/workspace/blob.bin") == data
    assert zf.testzip() is None


# -- the refusals --------------------------------------------------------------


async def test_a_file_that_holds_a_key_refuses_the_export_and_leaves_no_temp_file(demo, tmp_path):
    put(demo.project_root("demo"), "files/notes.md", f"the key is {KEY}\n".encode())
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([KEY]), app_version="0.1.0")
    assert exc.value.code == "export_refused" and "files/notes.md" in exc.value.message
    assert KEY not in exc.value.message and KEY not in (exc.value.detail or "")
    assert list((tmp_path / "exports").iterdir()) == []


async def test_a_key_across_a_block_edge_is_found(demo, tmp_path):
    put(demo.project_root("demo"), "files/big.txt", b"a" * 65_531 + KEY.encode())
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([KEY]), app_version="0.1.0")
    assert exc.value.code == "export_refused" and "files/big.txt" in exc.value.message
    assert list((tmp_path / "exports").iterdir()) == []


async def test_a_key_in_agent_json_is_found_in_the_bytes_that_go_out(demo):
    root = demo.project_root("demo")
    put(root, "agents/x/agent.json", json.dumps({"model": KEY}).encode())
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([KEY]), app_version="0.1.0")
    assert exc.value.code == "export_refused" and "agents/x/agent.json" in exc.value.message
    assert KEY not in exc.value.message


async def test_a_requirements_url_with_a_user_name_refuses_the_export(demo, tmp_path):
    put(demo.project_root("demo"), "environment/requirements.in", b"pkg @ https://u:p@h/p.whl\n")
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert "environment/requirements.in" in exc.value.message
    assert "u:p" not in exc.value.message
    assert list((tmp_path / "exports").iterdir()) == []


@pytest.mark.parametrize(
    "content",
    [b"a" * (transfer_format.REQUIREMENTS_MAX_BYTES + 1), b"caf\xe9\n"],
    ids=["too-large", "not-utf8"],
)
async def test_a_requirements_file_an_import_would_refuse_refuses_the_export(demo, content):
    put(demo.project_root("demo"), "environment/requirements.txt", content)
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert "environment/requirements.txt" in exc.value.message


async def test_an_agent_json_that_does_not_parse_refuses_the_export(demo, tmp_path):
    put(demo.project_root("demo"), "agents/x/agent.json", b'{"outputs": [{"name": "../x"}]}')
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert "agents/x/agent.json" in exc.value.message
    assert exc.value.detail and "outputs.0.name" in exc.value.detail
    assert list((tmp_path / "exports").iterdir()) == []


async def test_a_canvas_json_that_does_not_parse_refuses_the_export(demo):
    put(demo.project_root("demo"), "canvas.json", b'{"version": 1}')
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert "canvas.json" in exc.value.message
    assert exc.value.detail and "version" in exc.value.detail


async def test_a_parsed_file_over_its_cap_refuses_the_export(demo, monkeypatch):
    monkeypatch.setattr(transfer_format, "PARSED_FILE_MAX_BYTES", 16)
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    # The walk is in name order: agents/ comes before canvas.json.
    assert exc.value.message.startswith("agents/x/agent.json is larger than 16 bytes.")


async def test_too_little_free_space_refuses_with_export_no_space(demo, monkeypatch, tmp_path):
    monkeypatch.setattr(demo.exports, "free_bytes", lambda: 64 * 1024 * 1024)
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_no_space"
    assert exc.value.message == (
        "There is not enough free space for the export file. "
        "Free space in the app container, then export."
    )
    assert exports_of(demo) == []


# -- the facts -----------------------------------------------------------------


async def test_the_facts_of_a_normal_export(demo):
    root = demo.project_root("demo")
    put(root, "files/a.txt", b"12345")
    put(root, "files/.env", b"SECRET=1")
    snap = await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    facts = snap.facts
    assert facts.importable is True and facts.warnings == []
    assert facts.left_out == 1
    assert facts.zip_bytes == demo.exports.size(snap.name)
    with demo.exports.open(snap.name) as handle:
        zf = ZipFile(io.BytesIO(handle.read()))
    files = [i for i in zf.infolist() if not i.is_dir() and i.filename != "wocai-export.json"]
    assert facts.files == len(files)
    assert facts.content_bytes == sum(i.file_size for i in files)


async def test_the_facts_warn_when_the_counts_pass_an_import_limit(demo, monkeypatch):
    root = demo.project_root("demo")
    put(root, "files/a.txt", b"12345")
    put(root, "files/b.txt", b"123456")
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_MAX_FILES", 1)
    monkeypatch.setattr(transfer_format, "ZIP_MAX_ENTRIES", 2)
    facts = (await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")).facts
    assert facts.importable is False
    assert facts.warnings == [
        "This project holds more than 1 files. Another Wocai cannot import it.",
        "This project holds more than 2 files and folders. Another Wocai cannot import it.",
    ]


def test_the_warnings_name_the_count_limits_of_an_import():
    assert import_warnings(files=1, entries=2) == []
    assert import_warnings(files=5_000, entries=9_999) == []
    assert import_warnings(files=5_001, entries=10_000) == [
        "This project holds more than 5,000 files. Another Wocai cannot import it.",
        "This project holds more than 10,000 files and folders. Another Wocai cannot import it.",
    ]


# -- the size limits refuse (the user's decision of 2026-10-18) -------------------


async def test_a_project_over_the_total_limit_refuses_the_export(demo, monkeypatch, tmp_path):
    first = (await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")).facts
    demo.exports.remove(exports_of(demo)[0].name)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", first.content_bytes)
    assert (await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")).facts.importable
    for left in exports_of(demo):
        demo.exports.remove(left.name)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", first.content_bytes - 1)
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert "is larger than" in exc.value.message and "the limit for an export" in exc.value.message
    assert exports_of(demo) == []


async def test_a_file_over_the_file_limit_refuses_the_export(demo, monkeypatch):
    put(demo.project_root("demo"), "files/zbig.bin", b"x" * 100_001)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 100_000)
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert exc.value.message.startswith("files/zbig.bin is larger than 100,000 bytes")
    assert exports_of(demo) == []


async def test_a_zip_over_the_import_body_limit_refuses_the_export(demo, monkeypatch):
    # The files pass, but the zip's own records push it over the body limit.
    first = (await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")).facts
    for left in exports_of(demo):
        demo.exports.remove(left.name)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", first.content_bytes)
    monkeypatch.setattr(transfer_format, "ZIP_MARGIN_BYTES", 0)
    with pytest.raises(PathError) as exc:
        await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    assert exc.value.code == "export_refused"
    assert exc.value.message == (
        f"The export file is larger than {first.content_bytes:,} bytes, the limit for an import. "
        "Remove files, then export."
    )
    assert exports_of(demo) == []


async def test_the_writer_checks_the_bytes_it_wrote_against_the_limits(demo, monkeypatch):
    # The canvas and each agent.json are written again, so their size can
    # differ from the plan's: the writer checks what it wrote.
    root = demo.project_root("demo")
    put(root, "files/zbig.bin", b"x" * 100_001)
    plan = plan_export(root, "demo")
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 100_000)
    with pytest.raises(PathError) as exc:
        write_export(
            root, "demo", plan, io.BytesIO(), KeyScanner([]), app_version="0.1.0", now="2026-01-01T00:00:00Z"
        )
    assert exc.value.code == "export_refused" and "files/zbig.bin" in exc.value.message
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 1_000_000)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", plan.content_bytes - 1)
    with pytest.raises(PathError) as exc:
        write_export(
            root, "demo", plan, io.BytesIO(), KeyScanner([]), app_version="0.1.0", now="2026-01-01T00:00:00Z"
        )
    assert exc.value.code == "export_refused" and "the limit for an export" in exc.value.message


async def test_the_files_panel_import_limits_do_not_limit_the_export(demo, monkeypatch):
    put(demo.project_root("demo"), "files/zbig.bin", b"x" * 100_001)
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 10)
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 10)
    facts = (await demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")).facts
    assert facts.importable is True and facts.warnings == []


# -- the lock (I2) ---------------------------------------------------------------


async def test_the_snapshot_never_suspends_inside_the_project_lock(demo):
    task = asyncio.ensure_future(demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0"))
    await asyncio.sleep(0)
    assert task.done()  # I2: one loop step, no await inside
    task.result()


async def test_a_write_that_comes_after_the_snapshot_is_not_in_it(demo):
    await demo.apply(WriteFile(project="demo", path="files/a.txt", text="old"), USER)
    snap, _ = await asyncio.gather(
        demo.export_snapshot("demo", KeyScanner([]), app_version="0.1.0"),
        demo.apply(WriteFile(project="demo", path="files/a.txt", text="new"), USER),
    )
    with demo.exports.open(snap.name) as handle:
        assert ZipFile(io.BytesIO(handle.read())).read("demo/files/a.txt") == b"old"
    assert (demo.project_root("demo") / "files/a.txt").read_bytes() == b"new"


async def test_the_shared_fixture_gives_a_real_export(exported_demo_zip):
    zf = ZipFile(io.BytesIO(exported_demo_zip))
    assert zf.namelist()[0] == "wocai-export.json"
    assert "demo/agents/x/agent.json" in zf.namelist()


# -- the export area (L2) --------------------------------------------------------


@posix_only
def test_the_export_file_is_0600_in_a_0700_folder(tmp_path):
    area = ExportArea(tmp_path / "exports")
    assert not (tmp_path / "exports").exists()  # __init__ makes nothing
    name, handle = area.create()
    with handle:
        handle.write(b"zip")
    assert stat.S_IMODE((tmp_path / "exports").stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "exports" / name).stat().st_mode) == 0o600
    assert area.size(name) == 3
    with area.open(name) as reader:
        assert reader.read() == b"zip"
    area.remove(name)
    area.remove(name)  # a missing file is fine
    assert list((tmp_path / "exports").iterdir()) == []


@pytest.mark.parametrize("name", ["../x.zip", "export-A.zip", "export-.zip", "x.zip", "export-a.zip/b"])
def test_a_name_that_is_not_an_export_name_is_refused(tmp_path, name):
    area = ExportArea(tmp_path / "exports")
    area.create()[1].close()
    for call in (area.open, area.size, area.remove):
        with pytest.raises(PathError):
            call(name)


@posix_only
def test_a_link_in_the_export_area_is_not_followed(tmp_path):
    area = ExportArea(tmp_path / "exports")
    area.create()[1].close()
    (tmp_path / "secret").write_bytes(b"s")
    os.symlink(tmp_path / "secret", tmp_path / "exports" / "export-link.zip")
    with pytest.raises(OSError):
        area.open("export-link.zip")
    area.remove("export-link.zip")  # removes the link, never its target
    assert (tmp_path / "secret").read_bytes() == b"s"


@posix_only
def test_a_link_at_the_area_root_is_refused(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    os.symlink(tmp_path / "elsewhere", tmp_path / "exports")
    area = ExportArea(tmp_path / "exports")
    with pytest.raises(OSError):
        area.create()
    assert list((tmp_path / "elsewhere").iterdir()) == []


def test_the_sweep_removes_the_export_files_only(tmp_path):
    area = ExportArea(tmp_path / "exports")
    assert area.sweep() == 0  # no folder yet
    area.create()[1].close()
    (tmp_path / "exports" / "export-old.zip").write_bytes(b"x")
    (tmp_path / "exports" / "keep.txt").write_bytes(b"k")
    assert area.sweep() == 2
    assert [p.name for p in (tmp_path / "exports").iterdir()] == ["keep.txt"]


def test_the_free_space_of_the_area(tmp_path):
    assert ExportArea(tmp_path / "exports").free_bytes() > 0
