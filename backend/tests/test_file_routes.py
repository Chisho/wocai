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
from wocai.store.paths import PathError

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


async def test_a_listing_stops_at_its_cap(http, tmp_path, monkeypatch):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 3)
    root = project(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt", "d.txt", "e.txt"):
        put(root, f"files/{name}", b"x")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert len(listing["entries"]) == 3 and listing["truncated"] is True
    names = [entry["name"] for entry in listing["entries"]]
    assert names == sorted(names)


async def test_a_listing_at_its_cap_is_not_truncated(http, tmp_path, monkeypatch):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 3)
    root = project(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt"):
        put(root, f"files/{name}", b"x")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert len(listing["entries"]) == 3 and listing["truncated"] is False


async def test_a_folders_items_stop_at_the_cap(http, tmp_path, monkeypatch):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 3)
    root = project(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt", "d.txt", "e.txt"):
        put(root, f"files/big/{name}", b"x")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert [(entry["name"], entry["items"]) for entry in listing["entries"]] == [("big", 3)]
    assert listing["truncated"] is False


async def test_the_scan_of_a_folder_of_hidden_names_stops_and_says_truncated(http, tmp_path, monkeypatch):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 2)  # a scan looks at 8 names
    root = project(tmp_path)
    for number in range(40):
        put(root, f"files/.hidden-{number:02d}.tmp", b"x")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert listing["entries"] == [] and listing["truncated"] is True


async def test_a_folder_within_the_scan_limit_is_not_truncated_by_its_hidden_names(
    http, tmp_path, monkeypatch
):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 2)
    root = project(tmp_path)
    for number in range(6):
        put(root, f"files/.hidden-{number}.tmp", b"x")
    put(root, "files/a.txt", b"x")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert [entry["name"] for entry in listing["entries"]] == ["a.txt"]
    assert listing["truncated"] is False


def test_the_scan_helpers_look_at_no_more_than_the_examine_limit(tmp_path):
    from wocai.store import confined

    for number in range(30):
        put(tmp_path, f"d/.h{number}.tmp", b"x")
    looked: list[str] = []

    def keep(name: str, what: str) -> bool:
        looked.append(name)
        return False

    found, more = confined.scan_capped(tmp_path, "d", limit=5, examine=7, keep=keep)
    assert (found, more) == ([], True) and len(looked) == 7
    looked.clear()
    assert confined.count_capped(tmp_path, "d", limit=5, examine=7, keep=keep) == 0
    assert len(looked) == 7


@pytest.mark.parametrize("children, truncated", [(7, False), (8, True)])
def test_the_scan_is_truncated_only_past_the_examine_limit(tmp_path, children, truncated):
    """Exactly `examine` children: every one was looked at, so the flag is
    off. One more: not every entry was examined, so the flag is on, also
    when no name is kept."""
    from wocai.store import confined

    for number in range(children):
        put(tmp_path, f"d/.h{number}.tmp", b"x")
    hidden = lambda name, what: False  # noqa: E731
    found, more = confined.scan_capped(tmp_path, "d", limit=50, examine=7, keep=hidden)
    assert (found, more) == ([], truncated)
    shown = lambda name, what: True  # noqa: E731
    found, more = confined.scan_capped(tmp_path, "d", limit=50, examine=7, keep=shown)
    assert (len(found), more) == (7, truncated)
    assert confined.count_capped(tmp_path, "d", limit=50, examine=7, keep=shown) == 7


@pytest.mark.parametrize("hidden, truncated", [(7, False), (8, True)])
async def test_a_listing_is_truncated_only_past_its_scan_limit(
    http, tmp_path, monkeypatch, hidden, truncated
):
    monkeypatch.setattr(store_module, "INDEX_MAX_ENTRIES", 2)  # a scan looks at 8 names
    root = project(tmp_path)
    for number in range(hidden):
        put(root, f"files/.hidden-{number}.tmp", b"x")
    put(root, "files/a.txt", b"x")
    listing = (await http.get("/api/projects/demo/listing", params={"path": "files"})).json()
    assert listing["truncated"] is truncated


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


async def test_a_length_of_four_bytes_and_up_gives_exactly_that_many(http, tmp_path):
    put(project(tmp_path), "files/a.txt", b"abcdefgh")
    put(project(tmp_path), "files/u.txt", "aé€".encode("utf-8"))  # 1 + 2 + 3 bytes
    url = "/api/projects/demo/file/range"
    for length in (4, 5, 6):
        body = (await http.get(url, params={"path": "files/a.txt", "length": length})).json()
        assert (body["text"], body["end"]) == ("abcdefgh"[:length], length)
    # A character that does not fit is left out; `end` says where the next read starts.
    # Four bytes always hold one whole character, so a read always moves on.
    four = (await http.get(url, params={"path": "files/u.txt", "offset": 1, "length": 4})).json()
    assert (four["offset"], four["text"], four["end"]) == (1, "é", 3)
    rest = (await http.get(url, params={"path": "files/u.txt", "offset": 3, "length": 4})).json()
    assert (rest["text"], rest["end"]) == ("€", 6)
    tail = (await http.get(url, params={"path": "files/u.txt", "offset": -1})).json()
    assert (tail["offset"], tail["text"], tail["end"]) == (6, "", 6)


async def test_a_lone_surrogate_from_json_is_an_invalid_name_not_a_crash(http, tmp_path):
    put(project(tmp_path), "files/a.txt", b"a")
    body = '{"path": "files/a.txt", "to": "files/\\ud800"}'
    response = await http.post(
        "/api/projects/demo/move", content=body, headers={"content-type": "application/json"}
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "invalid_name"
    assert (project(tmp_path) / "files" / "a.txt").read_bytes() == b"a"


@pytest.mark.parametrize("length", [-1, 0, 1, 3])
async def test_a_length_below_four_bytes_is_refused(http, tmp_path, length):
    put(project(tmp_path), "files/a.txt", b"abcdef")
    response = await http.get(
        "/api/projects/demo/file/range", params={"path": "files/a.txt", "length": length}
    )
    assert response.status_code == 422
    store = store_module.ProjectStore(projects_root=tmp_path / "projects")
    with pytest.raises(PathError) as exc:
        store.read_range("demo", "files/a.txt", 0, length)
    assert exc.value.code == "invalid_name"


async def test_bytes_that_are_not_utf8_read_as_replacement_characters(http, tmp_path):
    put(project(tmp_path), "files/bin.dat", b"ab\xffcd")
    body = (await http.get("/api/projects/demo/file/range", params={"path": "files/bin.dat"})).json()
    assert body["text"] == "ab�cd" and body["end"] == 5


@pytest.mark.parametrize(
    "path",
    [
        "canvas.json",
        "CANVAS.JSON",
        "./canvas.json",
        "History/x",
        "history/log.jsonl",
        "assistant/transcript.jsonl",
    ],
)
async def test_a_range_read_of_a_store_owned_file_is_refused(http, path):
    response = await http.get("/api/projects/demo/file/range", params={"path": path})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "store_owned"


@posix_only
async def test_a_range_read_through_a_link_to_a_store_owned_file_is_refused(http, tmp_path):
    root = project(tmp_path)
    os.symlink(root / "canvas.json", root / "files" / "canvas-link.json")
    os.symlink(root / "history", root / "files" / "history-link")
    for path in ("files/canvas-link.json", "files/history-link/log.jsonl"):
        response = await http.get("/api/projects/demo/file/range", params={"path": path})
        assert response.status_code == 400, path
        assert response.json()["error"]["code"] == "path_outside_project", path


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


async def test_an_empty_version_counts_as_no_version(http):
    await http.post(
        "/api/projects/demo/files",
        data={"x": "0", "y": "0"},
        files={"uploads": ("pic.png", PNG, "application/octet-stream")},
    )
    empty = await http.get("/api/projects/demo/raw", params={"path": "files/pic.png", "v": ""})
    assert empty.status_code == 200 and empty.headers["cache-control"] == "no-store"


def test_a_modified_time_is_cut_to_the_microsecond_by_integer_arithmetic():
    assert store_module._iso(1_700_000_000_123_456_789) == "2023-11-14T22:13:20.123456Z"
    # A float rounds this up to the next second.
    assert store_module._iso(1_700_000_000_999_999_999) == "2023-11-14T22:13:20.999999Z"
    assert store_module._iso(0) == "1970-01-01T00:00:00.000000Z"


# -- non-finite positions (security L1) ---------------------------------


def canvas_bytes(tmp_path: Path) -> bytes:
    return (project(tmp_path) / "canvas.json").read_bytes()


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf"])
async def test_a_drop_with_a_non_finite_coordinate_is_refused(http, tmp_path, bad):
    before = canvas_bytes(tmp_path)
    response = await http.post(
        "/api/projects/demo/files",
        data={"x": bad, "y": "0"},
        files={"uploads": ("a.txt", b"a", "text/plain")},
    )
    assert response.status_code == 422, response.text
    assert canvas_bytes(tmp_path) == before
    assert not (project(tmp_path) / "files" / "a.txt").exists()
    after = await http.get("/api/projects/demo")
    assert after.status_code == 200, after.text


@pytest.mark.parametrize("bad", ["Infinity", "-Infinity", "NaN"])
async def test_a_node_move_to_a_non_finite_position_is_refused(http, tmp_path, bad):
    dropped = await http.post(
        "/api/projects/demo/files",
        data={"x": "0", "y": "0"},
        files={"uploads": ("a.txt", b"a", "text/plain")},
    )
    assert dropped.status_code == 200, dropped.text
    node_id = dropped.json()["project"]["canvas"]["nodes"][0]["id"]
    before = canvas_bytes(tmp_path)
    response = await http.patch(
        f"/api/projects/demo/nodes/{node_id}",
        content=('{"position": {"x": %s, "y": 0}}' % bad).encode(),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422, response.text
    assert canvas_bytes(tmp_path) == before


async def test_a_placement_at_a_non_finite_position_is_refused(http, tmp_path):
    put(project(tmp_path), "files/b.txt", b"b")
    before = canvas_bytes(tmp_path)
    response = await http.post(
        "/api/projects/demo/nodes",
        content=b'{"path": "files/b.txt", "position": {"x": 0, "y": Infinity}}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422, response.text
    assert canvas_bytes(tmp_path) == before
