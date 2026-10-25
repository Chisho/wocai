"""Pass 5 Task 2 (H3, I4, M4): the export plan walks only the app's parts and
follows no link. The observable surface is a real project folder on disk."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.transfer_fixtures import demo  # noqa: F401  (a pytest fixture)
from wocai.store import transfer_format
from wocai.store.commands import files as file_commands
from wocai.store.export import _size, plan_export
from wocai.store.paths import PathError, printable_cut
from wocai.store.transfer_format import (
    ExportManifest,
    app_part,
    path_refusal,
    root_refusal,
    segment_refusal,
)

posix_only = pytest.mark.skipif(os.name != "posix", reason="links and FIFOs; the container run covers this")


def put(root: Path, relpath: str, content: bytes = b"x") -> None:
    target = root / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


# -- the allow-list ----------------------------------------------------------


async def test_the_plan_holds_only_the_apps_parts(demo):
    root = demo.project_root("demo")
    for rel in (
        "files/a.txt",
        "agents/x/workspace/w.py",
        "notes.txt",
        "agents/x/extra.txt",
        "agents/x/runs/r1/out.md",
        "assistant/memory.md",
        "environment/logs/l.log",
        "environment/extra.txt",
    ):
        put(root, rel)
    plan = plan_export(root, "demo")
    rels = {e.relpath for e in plan.entries}
    assert {
        "canvas.json",
        "files/a.txt",
        "agents/x/soul.md",
        "agents/x/agent.json",
        "agents/x/workflow/10-a/rules.md",
        "agents/x/workspace/w.py",
        "environment/requirements.in",
    } <= rels
    assert not any(
        r.startswith(("history", "assistant", "agents/x/runs", "environment/logs"))
        or r in ("notes.txt", "agents/x/extra.txt", "environment/extra.txt")
        for r in rels
    )
    assert plan.left_out == 0


async def test_parents_come_before_children_and_the_totals_match(demo):
    root = demo.project_root("demo")
    put(root, "files/sub/deep/a.txt", b"12345")
    plan = plan_export(root, "demo")
    seen: set[str] = set()
    for entry in plan.entries:
        parent = entry.relpath.rpartition("/")[0]
        assert parent == "" or parent in seen, entry.relpath
        seen.add(entry.relpath)
    by_rel = {e.relpath: e for e in plan.entries}
    assert by_rel["files/sub"].kind == "dir" and by_rel["files/sub"].size == 0
    assert by_rel["files/sub/deep/a.txt"].kind == "file" and by_rel["files/sub/deep/a.txt"].size == 5
    files = [e for e in plan.entries if e.kind == "file"]
    assert plan.files == len(files)
    assert plan.content_bytes == sum(e.size for e in files)


async def test_dot_names_pycache_and_temp_names_are_left_out_and_counted(demo):
    root = demo.project_root("demo")
    put(root, "files/.env")
    put(root, "files/.git/HEAD")
    put(root, "files/.git/config")
    put(root, "agents/x/workspace/__pycache__/m.pyc")
    put(root, "files/a.txt~")
    put(root, "files/b.tmp")
    put(root, "files/d" + chr(127) + ".txt")
    plan = plan_export(root, "demo")
    assert plan.left_out == 6  # .git counts once (I4)
    assert not any(".git" in e.relpath or "pycache" in e.relpath for e in plan.entries)


async def test_a_name_the_app_cannot_use_is_left_out_and_counted(demo):
    root = demo.project_root("demo")
    put(root, "files/a:b.txt")
    assert plan_export(root, "demo").left_out == 1


@posix_only
@pytest.mark.parametrize("make", ["link_to_config", "link_to_other_project", "folder_link", "fifo"])
async def test_a_link_or_a_special_file_is_left_out_and_never_entered(demo, tmp_path, make):
    root = demo.project_root("demo")
    config = tmp_path / "config"
    config.mkdir()
    (config / "models.json").write_text('{"key": "secret"}')
    other = tmp_path / "projects" / "other" / "files"
    other.mkdir(parents=True)
    (other / "o.txt").write_text("o")
    if make == "link_to_config":
        (root / "agents/x/workspace/keys").symlink_to(config / "models.json")
    elif make == "link_to_other_project":
        (root / "files/other").symlink_to(other)
    elif make == "folder_link":
        (root / "agents/x/workspace").rmdir()
        (root / "agents/x/workspace").symlink_to(config)
    else:
        os.mkfifo(root / "files/pipe")
    plan = plan_export(root, "demo")
    assert plan.left_out == 1
    assert all("keys" not in e.relpath and "other" not in e.relpath for e in plan.entries)
    if make == "folder_link":
        assert not any(e.relpath.startswith("agents/x/workspace") for e in plan.entries)
        assert not any("models.json" in e.relpath for e in plan.entries)


async def test_a_folder_that_goes_away_during_the_walk_is_left_out(demo, monkeypatch):
    from wocai.store import confined

    root = demo.project_root("demo")
    put(root, "files/gone/a.txt")
    put(root, "files/stays/b.txt")
    real = confined.listdir

    def listdir(folder, relpath):
        if relpath == "files/gone":
            raise FileNotFoundError(relpath)
        return real(folder, relpath)

    monkeypatch.setattr(confined, "listdir", listdir)
    plan = plan_export(root, "demo")
    rels = {e.relpath for e in plan.entries}
    assert "files/gone" not in rels and "files/stays/b.txt" in rels
    assert plan.left_out == 1
    assert plan.files == len([e for e in plan.entries if e.kind == "file"])


# -- the refusals ------------------------------------------------------------


async def test_names_equal_after_folding_refuse_the_export(demo):
    root = demo.project_root("demo")
    put(root, "files/Report.md")
    put(root, "files/report.md")
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused" and "files/Report.md" in exc.value.message
    assert "files/report.md" in exc.value.message


async def test_names_equal_after_nfc_refuse_the_export(demo):
    root = demo.project_root("demo")
    put(root, "files/é.txt")
    put(root, "files/é.txt")
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused"


async def test_a_path_deeper_than_32_levels_refuses_the_export(demo):
    root = demo.project_root("demo")
    put(root, "files/" + "/".join(["d"] * 31) + "/f.txt")  # 33 parts
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused" and "32" in exc.value.message


async def test_a_path_of_32_levels_goes_out(demo):
    root = demo.project_root("demo")
    put(root, "files/" + "/".join(["d"] * 30) + "/f.txt")  # 32 parts
    assert any(e.relpath.endswith("/f.txt") for e in plan_export(root, "demo").entries)


async def test_a_path_longer_than_1024_bytes_refuses_the_export(demo):
    root = demo.project_root("demo")
    put(root, "files/" + "/".join(c * 200 for c in "abcdef") + "/f.txt")
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused" and "1,024" in exc.value.message
    assert len(exc.value.message) < 400  # the name is cut (printable_cut)


async def test_too_many_entries_refuse_the_export(demo, monkeypatch):
    root = demo.project_root("demo")
    monkeypatch.setattr(transfer_format, "EXPORT_MAX_ENTRIES", 5)
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused" and "5" in exc.value.message


async def test_a_missing_canvas_json_refuses_the_export(demo):
    root = demo.project_root("demo")
    (root / "canvas.json").unlink()
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused" and "canvas.json" in exc.value.message


async def test_a_canvas_json_that_is_a_folder_refuses_the_export(demo):
    root = demo.project_root("demo")
    (root / "canvas.json").unlink()
    (root / "canvas.json").mkdir()
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused"


async def test_a_project_over_the_total_limit_refuses_the_export(demo, monkeypatch):
    root = demo.project_root("demo")
    put(root, "files/a.txt", b"12345")
    put(root, "files/b.txt", b"123456")
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 100_000)
    plan = plan_export(root, "demo")
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", plan.content_bytes)
    assert plan_export(root, "demo").content_bytes == plan.content_bytes  # the limit itself goes out
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", plan.content_bytes - 1)
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused"
    assert exc.value.message == (
        f"This project is larger than {plan.content_bytes - 1:,} bytes, the limit for an export. "
        "Remove files, then export."
    )


async def test_a_file_over_the_file_limit_refuses_the_export_and_names_it(demo, monkeypatch):
    root = demo.project_root("demo")
    put(root, "files/ok.bin", b"x" * 100_000)
    put(root, "files/zbig.bin", b"x" * 100_001)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 100_000)
    with pytest.raises(PathError) as exc:
        plan_export(root, "demo")
    assert exc.value.code == "export_refused"
    assert exc.value.message == (
        "files/zbig.bin is larger than 100,000 bytes, "
        "the limit for one file in an export. Make the file smaller or remove it, then export."
    )


def test_the_limits_are_shown_in_gib_mib_or_bytes():
    assert _size(1_073_741_824) == "1 GiB"
    assert _size(268_435_456) == "256 MiB"
    assert _size(1_082_130_432) == "1,032 MiB"
    assert _size(1_500) == "1,500 bytes"


# -- the pure rules of transfer_format ---------------------------------------


@pytest.mark.parametrize(
    "parts, kind, expected",
    [
        (("canvas.json",), "file", True),
        (("canvas.json",), "dir", False),
        (("files",), "dir", True),
        (("files",), "file", False),
        (("agents",), "dir", True),
        (("environment",), "dir", True),
        (("history",), "dir", False),
        (("assistant",), "dir", False),
        (("Files",), "dir", False),
        (("files", "any", "thing"), "file", True),
        (("agents", "x"), "dir", True),
        (("agents", "x"), "file", False),
        (("agents", "x", "soul.md"), "file", True),
        (("agents", "x", "agent.json"), "file", True),
        (("agents", "x", "Soul.md"), "file", False),
        (("agents", "x", "workflow"), "dir", True),
        (("agents", "x", "workspace"), "dir", True),
        (("agents", "x", "runs"), "dir", False),
        (("agents", "x", "workflow", "10-a", "rules.md"), "file", True),
        (("agents", "x", "workspace", "w.py"), "file", True),
        (("agents", "x", "runs", "r1"), "dir", False),
        (("environment", "requirements.in"), "file", True),
        (("environment", "requirements.txt"), "file", True),
        (("environment", "logs"), "dir", False),
        (("environment", "extra.txt"), "file", False),
        ((), "dir", False),
    ],
)
def test_app_part(parts, kind, expected):
    assert app_part(parts, kind) is expected


@pytest.mark.parametrize("name", ["a.txt", "README", "é", "10-a"])
def test_segment_refusal_lets_a_usable_name_pass(name):
    assert segment_refusal(name) is None


@pytest.mark.parametrize(
    "name",
    [".env", ".git", "__pycache__", "a~", "b.tmp", "d" + chr(127), "a:b", "x" * 256, "CON", "a.", "..", ""],
)
def test_segment_refusal_gives_a_reason(name):
    assert isinstance(segment_refusal(name), str)


@pytest.mark.parametrize("name", ["demo", "notes.tmp", "draft~", "__pycache__", "Résumé", "a" * 250])
def test_root_refusal_lets_a_usable_project_id_pass(name):
    assert root_refusal(name) is None


@pytest.mark.parametrize("name", ["日本語", "---", ".hidden", "a/b", "CON", "a" * 251, ""])
def test_root_refusal_gives_a_reason(name):
    assert isinstance(root_refusal(name), str)


def test_path_refusal():
    assert path_refusal("/".join(["d"] * 32)) is None
    assert path_refusal("/".join(["d"] * 33)) is not None
    assert path_refusal("a" * 1024) is None
    assert path_refusal("a" * 1025) is not None
    assert path_refusal("é" * 513) is not None  # 1,026 bytes


def test_the_constants_have_the_exact_values():
    assert transfer_format.EXPORT_MANIFEST == "wocai-export.json"
    assert transfer_format.EXPORT_FORMAT == "wocai-project"
    assert transfer_format.EXPORT_VERSION == 2
    assert transfer_format.PROJECT_IMPORT_MAX_FILES == 5_000
    assert transfer_format.PROJECT_IMPORT_FILE_MAX_BYTES == 268_435_456
    assert transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES == 1_073_741_824
    assert transfer_format.ZIP_MAX_ENTRIES == 10_000
    assert transfer_format.ZIP_MAX_DIRECTORY_BYTES == 8_388_608
    assert transfer_format.ZIP_MARGIN_BYTES == 8_388_608
    assert transfer_format.PATH_MAX_DEPTH == 32
    assert transfer_format.PATH_MAX_BYTES == 1_024
    assert transfer_format.MANIFEST_MAX_BYTES == 65_536
    assert transfer_format.REQUIREMENTS_MAX_BYTES == 262_144
    assert transfer_format.PARSED_FILE_MAX_BYTES == 8_388_608
    assert transfer_format.EXPORT_MAX_ENTRIES == 50_000
    # The Files panel's caps are not the project import's caps; they stay.
    assert file_commands.IMPORT_FILE_MAX_BYTES == 104_857_600
    assert file_commands.IMPORT_MAX_FILES == 1_000


def test_the_manifest_is_strict():
    good = {
        "format": "wocai-project",
        "version": 2,
        "project": "demo",
        "exported_at": "2026-10-17T10:00:00Z",
        "app": "1.2.3+x",
    }
    assert ExportManifest(**good).project == "demo"
    for bad in (
        {**good, "extra": 1},
        {**good, "format": "other"},
        {**good, "exported_at": "2026-10-17 10:00:00"},
        {**good, "app": "has space"},
        {**good, "project": "p" * 251},
    ):
        with pytest.raises(ValueError):
            ExportManifest(**bad)


def test_printable_cut():
    assert printable_cut("a/b") == "a/b"
    assert printable_cut("a\nb") == "a\\x0ab"
    assert printable_cut("x" * 300) == "x" * 200 + "…"
    assert printable_cut("x" * 20, limit=10) == "x" * 10 + "…"
