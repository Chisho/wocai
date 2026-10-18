"""Pass 5 Task 7 (M4, L3, L4, L6): the import plan reads the zip directory and
the few files it must parse, and refuses every entry that an export cannot
hold. An attacker writes the zip, so each test builds a hostile one. The plan
writes nothing; the observable surface is the plan or the one error."""

from __future__ import annotations

import io
import json
import struct
import zipfile
import zlib

import pytest
from pydantic import BaseModel

from tests.transfer_fixtures import demo, exported_demo_zip  # noqa: F401  (pytest fixtures)
from tests.zip_helpers import DEFAULT_MANIFEST, ZipSpec, make_zip, patch_bytes
from wocai.store import transfer_format
from wocai.store.canvas import Canvas
from wocai.store.commands import files as file_commands
from wocai.store.commands.agents import AgentSettings
from wocai.store.commands.files import ImportCaps
from wocai.store.paths import PathError
from wocai.store.project_import import ZIP_READ_ERRORS, ImportPlan, forbid_unknown, plan_import

CANVAS = ZipSpec("demo/canvas.json", b'{"version": 2, "nodes": [], "edges": []}')
SETTINGS = {
    "model": "glm",
    "budgets": {"stage_token_budget": None, "max_iterations": None},
    "outputs": [{"name": "report.md", "description": "", "pin": None}],
}


def agent_json(settings: dict = SETTINGS, agent: str = "x") -> ZipSpec:
    return ZipSpec(f"demo/agents/{agent}/agent.json", json.dumps(settings).encode("utf-8"))


def manifest(**changes) -> dict:
    return {**DEFAULT_MANIFEST, **changes}


def open_zip(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def plan(specs: list[ZipSpec], **kwargs) -> ImportPlan:
    return plan_import(open_zip(make_zip(specs, **kwargs)))


def readable(message: str) -> bool:
    """A message holds no control character and no name longer than the cut."""
    return all(ord(char) >= 32 and ord(char) != 127 for char in message) and len(message) < 900


def refused(data: bytes, code: str = "import_refused") -> PathError:
    with pytest.raises(PathError) as exc:
        plan_import(open_zip(data))
    assert exc.value.code == code, exc.value.message
    assert readable(exc.value.message), exc.value.message
    if exc.value.detail is not None:
        assert readable(exc.value.detail), exc.value.detail
    return exc.value


def refused_specs(specs: list[ZipSpec], code: str = "import_refused", **kwargs) -> PathError:
    return refused(make_zip(specs, **kwargs), code)


def raw_zip(entries: list[tuple[str, bytes]]) -> bytes:
    """Stored entries with a regular-file mode, in order, names repeated as
    given: for the bytes that `make_zip` compresses or does not repeat."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data in entries:
            info = zipfile.ZipInfo(name, (2026, 10, 17, 12, 0, 0))
            info.external_attr = 0o100644 << 16
            zf.writestr(info, data)
    return out.getvalue()


MANIFEST_BYTES = json.dumps(DEFAULT_MANIFEST).encode("utf-8")


def zero_mode(data: bytes, name: str) -> bytes:
    """`data` with the external attributes of `name` set to 0 in the central
    directory, as a zip tool with no Unix modes writes them. (`zipfile`
    writes 0o600 when they are 0.)"""
    patched = bytearray(data)
    at = patched.find(b"PK")
    while at >= 0:
        length, extra, comment = struct.unpack_from("<3H", patched, at + 28)
        if patched[at + 46 : at + 46 + length] == name.encode("utf-8"):
            patched[at + 38 : at + 42] = bytes(4)
            return bytes(patched)
        at = patched.find(b"PK", at + 46 + length + extra + comment)
    raise ValueError(f"zero_mode: {name!r} is not in the zip")


# -- a good zip ----------------------------------------------------------------


def test_an_export_of_the_app_plans_cleanly(exported_demo_zip):
    found = plan_import(open_zip(exported_demo_zip))
    assert found.agents == {"x": None}
    assert found.manifest.project == "demo"
    assert set(found.checked) == {"canvas.json", "agents/x/agent.json", "environment/requirements.in"}
    with open_zip(exported_demo_zip) as zf:
        assert found.checked["canvas.json"] == zf.read("demo/canvas.json")
        listed = {info.filename for info in zf.infolist()} - {transfer_format.EXPORT_MANIFEST}
    assert {e.info.filename for e in found.entries} == listed
    rels = {e.relpath: e.kind for e in found.entries}
    assert rels["agents/x/workspace"] == "dir"
    assert rels["agents/x/soul.md"] == "file"
    assert all(not e.relpath.endswith("/") for e in found.entries)


def test_a_hand_made_zip_with_implied_folders_plans():
    data = make_zip(
        [
            CANVAS,
            ZipSpec("demo/files/sub/a.txt", b"a"),
            ZipSpec("demo/files/\u00e9t\u00e9.txt", b"e"),
            agent_json(),
            ZipSpec("demo/agents/x/workflow/10-a/rules.md", b"r"),
            ZipSpec("demo/environment/requirements.txt", b"numpy==2.0\n"),
            ZipSpec("demo/", method=zipfile.ZIP_STORED, mode=0o40755),
            ZipSpec("demo/files/empty/", method=zipfile.ZIP_STORED),
        ]
    )
    found = plan_import(open_zip(zero_mode(data, "demo/files/empty/")))
    assert found.agents == {"x": "glm"}
    assert found.checked["environment/requirements.txt"] == b"numpy==2.0\n"
    assert "" not in {e.relpath for e in found.entries}
    assert ("files/empty", "dir") in {(e.relpath, e.kind) for e in found.entries}
    assert "files/\u00e9t\u00e9.txt" in {e.relpath for e in found.entries}


# -- the manifest (L4) ---------------------------------------------------------


def test_no_manifest_is_not_a_wocai_export():
    error = refused_specs([CANVAS], manifest=None)
    assert error.message == "This file is not a Wocai export."


def test_another_format_is_not_a_wocai_export():
    assert refused_specs([CANVAS], manifest=manifest(format="other")).message == (
        "This file is not a Wocai export."
    )


@pytest.mark.parametrize("data", [b"[not json", b"\xff\xfe{}", b"[]", b"[" * 70_000])
def test_a_manifest_that_is_not_json_is_not_a_wocai_export(data):
    data = data[: transfer_format.MANIFEST_MAX_BYTES]
    error = refused(raw_zip([(transfer_format.EXPORT_MANIFEST, data), ("demo/canvas.json", CANVAS.data)]))
    assert error.message.startswith("This file is not a Wocai export")


def test_an_unknown_format_version_is_refused():
    error = refused_specs([CANVAS], manifest=manifest(version=2))
    assert error.message == "This export has format version 2. This Wocai reads version 1 only."


@pytest.mark.parametrize("version", [True, 1.0, "1"])
def test_a_version_that_only_looks_like_1_is_refused(version):
    assert "format version" in refused_specs([CANVAS], manifest=manifest(version=version)).message


def test_an_unknown_manifest_field_is_refused():
    error = refused_specs([CANVAS], manifest=manifest(author="x"))
    assert "manifest" in error.message
    assert "author" in (error.detail or "")


def test_a_manifest_over_64_kib_is_refused():
    limit = transfer_format.MANIFEST_MAX_BYTES
    padded = MANIFEST_BYTES[:-1] + b" " * (limit + 1 - len(MANIFEST_BYTES)) + b"}"
    assert len(padded) == limit + 1 and json.loads(padded) == DEFAULT_MANIFEST
    entries = [(transfer_format.EXPORT_MANIFEST, padded), ("demo/canvas.json", CANVAS.data)]
    assert "65,536" in refused(raw_zip(entries)).message
    exact = MANIFEST_BYTES[:-1] + b" " * (limit - len(MANIFEST_BYTES)) + b"}"
    plan_import(open_zip(raw_zip([(transfer_format.EXPORT_MANIFEST, exact), ("demo/canvas.json", CANVAS.data)])))


def test_the_manifest_must_name_the_one_root_folder():
    error = refused_specs([CANVAS], manifest=manifest(project="other"))
    assert "other" in error.message and "demo" in error.message


def test_a_root_folder_that_is_not_a_project_id_is_refused():
    error = refused_specs([ZipSpec(".hidden/canvas.json", CANVAS.data)], manifest=manifest(project=".hidden"))
    assert "project folder name" in error.message


def test_two_root_folders_are_refused():
    error = refused_specs([CANVAS, ZipSpec("other/canvas.json", CANVAS.data)])
    assert "other" in error.message


def test_a_file_beside_the_root_folder_is_refused():
    assert "beside the project folder" in refused_specs([CANVAS, ZipSpec("README.txt", b"x")]).message


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_the_manifest_twice_is_refused():
    name = transfer_format.EXPORT_MANIFEST
    error = refused(raw_zip([(name, MANIFEST_BYTES), (name, MANIFEST_BYTES), ("demo/canvas.json", CANVAS.data)]))
    assert "twice" in error.message


# -- the names (M4) ------------------------------------------------------------


BAD_SEGMENT = "a name in the path is empty"


@pytest.mark.parametrize(
    "name, reason",
    [
        ("/demo/files/a", "absolute path"),
        ("demo/../x", BAD_SEGMENT),
        ("demo\\files\\a", "backslash"),
        ("demo/files/C:x", BAD_SEGMENT),
        ("C:/demo/files/a", "drive letter"),
        ("demo/files/\x7f.txt", "control character"),
        ("demo/files/\x1b[31m.txt", BAD_SEGMENT),
        ("demo/files/.env", "starts with a dot"),
        ("demo/files/__pycache__/a.pyc", "Python cache"),
        ("demo/files/a.tmp", "temporary"),
        ("demo/files/CON.txt", BAD_SEGMENT),
        ("demo/files//a", BAD_SEGMENT),
        ("demo/files/a ", BAD_SEGMENT),
        ("demo/" + "a/" * 32 + "f", "33 levels; the limit is 32"),
        ("demo/files/" + "a" * 1_020, BAD_SEGMENT),
        ("demo/files/" + "/".join(["b" * 200] * 6), "1,211 bytes in UTF-8; the limit is 1,024"),
    ],
)
def test_a_refused_name_stops_the_import(name, reason):
    error = refused_specs([CANVAS, ZipSpec(name, b"x")])
    assert reason in error.message
    assert "'" not in error.message  # never the repr of validate_segment


def test_a_path_over_1024_bytes_names_the_limit():
    error = refused_specs([CANVAS, ZipSpec("demo/files/" + "/".join(["b" * 200] * 6), b"x")])
    assert "1,024" in error.message


def test_a_nul_in_a_name_is_refused():
    data = patch_bytes(make_zip([CANVAS, ZipSpec("demo/files/aXb.txt", b"x")]), b"aXb", b"a\x00b")
    error = refused(data)
    assert "\\x00" in error.message


def test_a_non_ascii_name_without_the_utf8_flag_is_refused():
    data = patch_bytes(make_zip([CANVAS, ZipSpec("demo/files/XY.txt", b"x")]), b"XY", b"\xc3\xa9")
    with open_zip(data) as zf:
        info = zf.infolist()[-1]
        assert not info.flag_bits & 0x800 and not info.filename.isascii()
    assert "UTF-8" in refused(data).message


def renamed_zip(entries: list[tuple[str, bytes, str | None]]) -> bytes:
    """Stored entries; a third value not None goes into a 0x7075 extra field
    (the Info-ZIP Unicode Path), which zipfile takes as the name."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data, renamed in entries:
            info = zipfile.ZipInfo(name, (2026, 10, 17, 12, 0, 0))
            info.external_attr = 0o100644 << 16
            if renamed is not None:
                other = renamed.encode("utf-8")
                crc = zlib.crc32(name.encode("ascii"))
                info.extra = struct.pack("<HHBL", 0x7075, 5 + len(other), 1, crc) + other
            zf.writestr(info, data)
    return out.getvalue()


@pytest.mark.parametrize("renamed", ["entry", "manifest"])
def test_a_unicode_path_field_that_renames_an_entry_is_refused(renamed):
    """Then `filename` is not `orig_filename`."""
    entries = [
        (transfer_format.EXPORT_MANIFEST, MANIFEST_BYTES, "demo/x" if renamed == "manifest" else None),
        ("demo/canvas.json", CANVAS.data, None),
        ("demo/files/a.txt", b"x", "demo/notes.txt" if renamed == "entry" else None),
    ]
    data = renamed_zip(entries)
    with open_zip(data) as zf:
        assert any(info.filename != info.orig_filename for info in zf.infolist())
    assert "changes" in refused(data).message


def test_names_equal_after_folding_are_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/files/A.txt", b"a"), ZipSpec("demo/files/a.txt", b"b")])
    assert "files/A.txt" in error.message and "files/a.txt" in error.message


def test_names_equal_after_nfc_are_refused():
    error = refused_specs(
        [CANVAS, ZipSpec("demo/files/\u00e9.txt", b"a"), ZipSpec("demo/files/e\u0301.txt", b"b")]
    )
    assert "ignores case or accents" in error.message


def test_folders_equal_after_folding_are_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/files/Sub/a.txt", b"a"), ZipSpec("demo/files/sub/b.txt", b"b")])
    assert "ignores case" in error.message


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_the_same_name_twice_is_refused():
    entries = [(transfer_format.EXPORT_MANIFEST, MANIFEST_BYTES), ("demo/canvas.json", CANVAS.data)]
    error = refused(raw_zip([*entries, ("demo/files/a.txt", b"1"), ("demo/files/a.txt", b"2")]))
    assert "twice" in error.message


@pytest.mark.parametrize(
    "first, second",
    [("demo/files/a", "demo/files/a/b"), ("demo/files/a/b", "demo/files/a"), ("demo/files/a", "demo/files/a/")],
)
def test_a_path_that_is_a_file_and_a_folder_is_refused(first, second):
    def spec(name: str) -> ZipSpec:
        if name.endswith("/"):
            return ZipSpec(name, mode=0o40755, method=zipfile.ZIP_STORED)
        return ZipSpec(name, b"x")

    error = refused_specs([CANVAS, spec(first), spec(second)])
    assert "folder" in error.message


def test_a_folder_entry_with_data_is_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/files/d/", b"x", mode=0o40755, method=zipfile.ZIP_STORED)])
    assert "holds data" in error.message


def test_a_root_folder_entry_with_data_is_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/", b"x", mode=0o40755, method=zipfile.ZIP_STORED)])
    assert "holds data" in error.message


# -- the allow-list (M4) -------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "demo/notes.txt",
        "demo/history/log.jsonl",
        "demo/assistant/memory.md",
        "demo/agents/x/runs/r/out.md",
        "demo/environment/logs/l.log",
        "demo/environment/extra.txt",
        "demo/agents/x/extra.txt",
        "demo/Canvas.json",
        "demo/agents/x/soul.md/y",
        "demo/Files/a.txt",
        "demo/agents/x/Workspace/a.py",
        "demo/agents/file.txt",
    ],
)
def test_an_entry_an_export_cannot_hold_is_refused(name):
    error = refused_specs([CANVAS, ZipSpec(name, b"x")])
    assert "cannot hold" in error.message


def test_a_folder_entry_an_export_cannot_hold_is_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/history/", mode=0o40755, method=zipfile.ZIP_STORED)])
    assert "cannot hold" in error.message


# -- the entry types (L3) ------------------------------------------------------


@pytest.mark.parametrize("mode", [0o120777, 0o010644, 0o060644, 0o020644, 0o140644, 0o644])
def test_a_link_or_a_special_entry_is_refused(mode):
    error = refused_specs([CANVAS, ZipSpec("demo/files/a", b"x", mode=mode)])
    assert "regular file" in error.message


def test_a_folder_mode_on_a_file_name_is_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/files/a", mode=0o40755, method=zipfile.ZIP_STORED)])
    assert "mode of a folder" in error.message


def test_a_file_mode_on_a_folder_name_is_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/files/a/", mode=0o100644, method=zipfile.ZIP_STORED)])
    assert "mode of a file" in error.message


def test_a_mode_of_0_is_taken_from_the_name():
    data = zero_mode(make_zip([CANVAS, ZipSpec("demo/files/a", b"x")]), "demo/files/a")
    with open_zip(data) as zf:
        assert zf.getinfo("demo/files/a").external_attr == 0
    found = plan_import(open_zip(data))
    assert ("files/a", "file") in {(e.relpath, e.kind) for e in found.entries}


def test_an_encrypted_entry_is_refused():
    assert "encrypted" in refused_specs([CANVAS, ZipSpec("demo/files/a", b"x", flag_bits=0x1)]).message


def test_an_encrypted_manifest_is_refused():
    specs = [ZipSpec(transfer_format.EXPORT_MANIFEST, MANIFEST_BYTES, flag_bits=0x1), CANVAS]
    assert "encrypted" in refused_specs(specs, manifest=None).message


def test_a_method_other_than_stored_or_deflate_is_refused():
    error = refused_specs([CANVAS, ZipSpec("demo/files/a", b"x", method=zipfile.ZIP_BZIP2)])
    assert "compression" in error.message


# -- the directory limits ------------------------------------------------------


def test_the_directory_limits_stop_the_import(monkeypatch):
    size = len(CANVAS.data)
    specs = [CANVAS, ZipSpec("demo/files/a", b"a" * (size + 1)), ZipSpec("demo/files/b", b"1")]
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", size)
    error = refused_specs(specs, "import_too_large")
    assert "demo/files/a" in error.message and f"{size + 1:,} bytes" in error.message
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 10_000)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", 2 * size + 1)
    assert f"{2 * size + 1:,}" in refused_specs(specs, "import_too_large").message
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", 2 * size + 2)
    plan(specs)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_MAX_FILES", 2)
    assert "2" in refused_specs(specs, "import_too_many").message


def test_the_limits_count_only_the_files_of_the_project(monkeypatch):
    """Ruling R3: the manifest is not one of the files, and folders are not files."""
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_MAX_FILES", 1)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", len(CANVAS.data))
    plan([CANVAS, ZipSpec("demo/files/", mode=0o40755, method=zipfile.ZIP_STORED)])


def test_the_files_panel_limits_do_not_limit_a_project_import(monkeypatch):
    """The user's decision of 2026-10-18: a project import has its own, larger limits."""
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 1)
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 1)
    plan([CANVAS, ZipSpec("demo/files/a", b"a" * 1_000)])


# -- the content (L6) ----------------------------------------------------------


def test_a_missing_canvas_json_is_refused():
    assert "canvas.json" in refused_specs([ZipSpec("demo/files/a", b"x")]).message


@pytest.mark.parametrize(
    "data",
    [b"{not json", b"\xff\xfe{}", b"[" * 100_000, b'{"version": 1, "nodes": [], "edges": []}', b"[]"],
)
def test_a_canvas_json_that_is_not_valid_is_refused(data):
    assert "canvas.json" in refused_specs([ZipSpec("demo/canvas.json", data)]).message


def test_a_key_twice_in_one_object_is_refused():
    data = b'{"version": 2, "nodes": [], "edges": [{"id": "e", "weight": 1}], "edges": []}'
    assert "twice" in refused_specs([ZipSpec("demo/canvas.json", data)]).message


def test_a_canvas_json_over_the_parse_cap_is_refused(monkeypatch):
    monkeypatch.setattr(transfer_format, "PARSED_FILE_MAX_BYTES", len(CANVAS.data) - 1)
    assert "canvas.json" in refused_specs([CANVAS]).message


def test_an_unknown_field_in_canvas_json_is_refused():
    data = json.dumps({"version": 2, "nodes": [], "edges": [], "extra": 1}).encode("utf-8")
    error = refused_specs([ZipSpec("demo/canvas.json", data)])
    assert "canvas.json" in error.message and "extra" in error.message


def test_an_unknown_field_in_a_node_position_is_refused():
    node = {"id": "n1", "type": "input", "path": "files/a", "position": {"x": 0, "y": 0, "z": 1}}
    data = json.dumps({"version": 2, "nodes": [node], "edges": []}).encode("utf-8")
    assert "nodes.0.position.z" in refused_specs([ZipSpec("demo/canvas.json", data)]).message


def test_an_unknown_field_in_an_output_entry_is_refused():
    settings = {**SETTINGS, "outputs": [{"name": "r.md", "pin": None, "colour": "red"}]}
    error = refused_specs([CANVAS, agent_json(settings)])
    assert "agents/x/agent.json" in error.message and "outputs.0.colour" in error.message


def test_an_agent_json_that_is_not_valid_is_refused():
    settings = {**SETTINGS, "budgets": {"max_iterations": -1}}
    error = refused_specs([CANVAS, agent_json(settings)])
    assert "agents/x/agent.json" in error.message
    assert "max_iterations" in (error.detail or "")


def test_a_pin_that_is_not_null_is_refused():
    settings = {**SETTINGS, "outputs": [{"name": "r.md", "pin": "20260101-000000"}]}
    error = refused_specs([CANVAS, agent_json(settings)])
    assert "pin" in error.message and "r.md" in error.message


def test_a_requirements_file_over_256_kib_or_not_utf8_is_refused():
    over = b"a" * (transfer_format.REQUIREMENTS_MAX_BYTES + 1)
    for name in ("requirements.in", "requirements.txt"):
        error = refused_specs([CANVAS, ZipSpec(f"demo/environment/{name}", over)])
        assert name in error.message and "262,144" in error.message
        error = refused_specs([CANVAS, ZipSpec(f"demo/environment/{name}", b"numpy\xff\n")])
        assert name in error.message and "UTF-8" in error.message
    exact = b"a" * transfer_format.REQUIREMENTS_MAX_BYTES
    assert plan([CANVAS, ZipSpec("demo/environment/requirements.in", exact)]).checked[
        "environment/requirements.in"
    ] == exact


def test_a_damaged_entry_is_refused():
    data = make_zip([ZipSpec("demo/canvas.json", CANVAS.data, method=zipfile.ZIP_STORED)])
    damaged = patch_bytes(data, b'"edges": []}', b'"edges": []]')
    assert "canvas.json" in refused(damaged).message


# -- forbid_unknown --------------------------------------------------------------


class Leaf(BaseModel):
    a: int = 0


class Shapes(BaseModel):
    one: Leaf = Leaf()
    maybe: Leaf | None = None
    many: list[Leaf] = []
    named: dict[str, Leaf] = {}
    plain: str = ""


class Unwalked(BaseModel):
    pair: tuple[Leaf, Leaf] | None = None


@pytest.mark.parametrize(
    "data, place",
    [
        ({"plain": "x", "one": {"a": 1}}, None),
        ({"z": 1}, "z"),
        ({"one": {"b": 1}}, "one.b"),
        ({"maybe": None}, None),
        ({"maybe": {"b": 1}}, "maybe.b"),
        ({"many": [{"a": 1}, {"b": 1}]}, "many.1.b"),
        ({"named": {"k": {"a": 1}, "j": {"b": 1}}}, "named.j.b"),
        ({"many": "not a list", "one": 3, "named": []}, None),
        ([], None),
    ],
)
def test_forbid_unknown_walks_each_field_shape(data, place):
    assert forbid_unknown(Shapes, data) == place


def test_forbid_unknown_starts_at_the_given_place():
    assert forbid_unknown(Leaf, {"b": 1}, "outputs.0") == "outputs.0.b"


def test_forbid_unknown_walks_the_real_models():
    assert forbid_unknown(Canvas, {"edges": [{"id": "e", "weight": 1}]}) == "edges.0.weight"
    assert forbid_unknown(AgentSettings, {"budgets": {"tokens": 1}}) == "budgets.tokens"


def test_forbid_unknown_refuses_a_shape_it_cannot_walk():
    with pytest.raises(TypeError):
        forbid_unknown(Unwalked, {"pair": [{}, {}]})


# -- ImportCaps ------------------------------------------------------------------


def test_import_caps_take_their_own_file_limit():
    caps = ImportCaps(max_files=2)
    caps.next_file("a")
    caps.next_file("b")
    with pytest.raises(PathError) as exc:
        caps.next_file("c")
    assert exc.value.code == "import_too_many" and "2" in exc.value.message


def test_import_caps_read_the_default_limit_when_they_check(monkeypatch):
    caps = ImportCaps()
    monkeypatch.setattr(file_commands, "IMPORT_MAX_FILES", 1)
    caps.next_file("a")
    with pytest.raises(PathError) as exc:
        caps.next_file("b")
    assert exc.value.code == "import_too_many"


def test_import_caps_take_their_own_byte_limits(monkeypatch):
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 1)
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 1)
    caps = ImportCaps(max_file_bytes=10, max_total_bytes=15)
    caps.next_file("a")
    caps.add("a", 10)
    with pytest.raises(PathError) as exc:
        caps.add("a", 1)
    assert exc.value.code == "import_too_large" and "10 bytes" in exc.value.message
    caps.next_file("b")
    with pytest.raises(PathError) as exc:
        caps.add("b", 6)
    assert exc.value.code == "import_too_large" and "15 bytes" in exc.value.message


def test_import_caps_read_the_default_byte_limits_when_they_check(monkeypatch):
    caps = ImportCaps()
    caps.next_file("a")
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 5)
    with pytest.raises(PathError):
        caps.add("a", 6)
    caps.next_file("b")
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 7)
    with pytest.raises(PathError):
        caps.add("b", 2)


def test_import_caps_show_names_through_printable_cut(monkeypatch):
    name = "files/\x1b[31m" + "a" * 300
    caps = ImportCaps(max_files=0)
    with pytest.raises(PathError) as exc:
        caps.next_file(name)
    assert readable(exc.value.message) and "\\x1b" in exc.value.message and "'" not in exc.value.message
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 1)
    caps = ImportCaps()
    caps.next_file(name)
    with pytest.raises(PathError) as exc:
        caps.add(name, 2)
    assert readable(exc.value.message) and "\\x1b" in exc.value.message and "'" not in exc.value.message
    assert "…" in exc.value.message


# -- a hostile local header (fix round 1) ----------------------------------------


def bad_local_name(data: bytes, name: str, at: int = 10) -> bytes:
    """`data` with the LOCAL header of `name` marked UTF-8 (flag 0x800) and
    the byte `at` of its local name set to 0xff, which is not UTF-8. The
    central directory does not change, so `ZipFile()` opens the zip and
    only `ZipFile.open` reads the local name."""
    with open_zip(data) as zf:
        offset = zf.getinfo(name).header_offset
    patched = bytearray(data)
    flags = struct.unpack_from("<H", patched, offset + 6)[0] | 0x800
    patched[offset + 6 : offset + 8] = struct.pack("<H", flags)
    patched[offset + 30 + at] = 0xFF
    return bytes(patched)


@pytest.mark.parametrize("name", [transfer_format.EXPORT_MANIFEST, "demo/canvas.json"])
def test_a_local_name_that_is_not_utf8_is_refused(name):
    data = bad_local_name(make_zip([CANVAS]), name)
    with open_zip(data) as zf:
        with pytest.raises(UnicodeDecodeError):
            zf.open(name)
    assert "damaged" in refused(data).message


def test_the_zip_read_errors_are_one_public_tuple():
    assert UnicodeDecodeError in ZIP_READ_ERRORS or ValueError in ZIP_READ_ERRORS
    assert zipfile.BadZipFile in ZIP_READ_ERRORS and EOFError in ZIP_READ_ERRORS
