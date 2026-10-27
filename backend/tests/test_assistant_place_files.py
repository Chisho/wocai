"""TASK-078 (CR-012): an Assistant turn puts files that are already in the
project on the canvas, through the real HTTP API and the real store. One
history entry per node, authored by the turn; one undo of the turn takes
the nodes away and leaves every file. Only Copilot is faked: the fake
Copilot runs the `wocai` commands of the turn."""

from pathlib import Path

import pytest

from tests.copilot_helpers import final, write
from tests.phase_harness import copilot_starts, make_world, settle, with_wocai

PLACE_AND_WIRE = """\
wocai("add-node", "--type", "input", "--path", "files/a.csv")
wocai("add-node", "--type", "input", "--path", "files/b.py", "--position", json_file({"x": 5, "y": 6}))
wocai("add-node", "--type", "input", "--path", "agents/extractor/workspace/helper.py")
canvas = wocai("get-canvas")
assert "files/a.csv" not in canvas["not_on_canvas"]
by_path = {node["path"]: node["id"] for node in canvas["nodes"]}
wocai("connect", "--source", by_path["files/a.csv"], "--target", by_path["agents/extractor"], "--type", "data_in")
"""


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for w in make_world(tmp_path, monkeypatch, "place", watch=False):
        yield w


async def test_a_turn_places_files_and_wires_them_and_one_undo_takes_the_nodes_away(world):
    http, app, tmp_path = world
    root = tmp_path / "projects" / "place"
    (root / "files" / "a.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (root / "files" / "b.py").write_text("print(1)\n", encoding="utf-8")
    canvas_before = (root / "canvas.json").read_bytes()
    copilot_starts(
        tmp_path,
        [
            with_wocai('wocai("add-node", "--type", "agent", "--name", "extractor")'),
            write("agents/extractor/workspace/helper.py", "print(2)\n"),
            with_wocai(PLACE_AND_WIRE),
            final("Put the two files and the helper script on the canvas and wired the CSV."),
        ],
    )
    turn_id = (await http.post("/api/projects/place/assistant/turns", json={"text": "place my files"})).json()["turn_id"]
    await settle(app)

    turn = (await http.get("/api/projects/place/assistant/turns")).json()["turns"][0]
    assert turn["status"] == "finished", turn["reason"]
    commands = [c["command"] for c in turn["changes"]]
    assert commands.count("PlaceFile") == 3 and commands.count("Connect") == 1

    nodes = (await http.get("/api/projects/place")).json()["canvas"]["nodes"]
    by_path = {n["path"]: n for n in nodes}
    assert by_path["files/a.csv"]["type"] == "input"
    assert by_path["files/b.py"]["type"] == "input"
    assert by_path["files/b.py"]["position"] == {"x": 5.0, "y": 6.0}
    assert by_path["agents/extractor/workspace/helper.py"]["type"] == "script"

    entries = (await http.get("/api/projects/place/history")).json()["entries"]
    placed = [e for e in entries if e["command"] == "PlaceFile"]
    assert len(placed) == 3
    assert all(e["author"] == {"kind": "assistant", "id": turn_id} for e in placed)

    undone = await http.post("/api/projects/place/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    paths = {n["path"] for n in (await http.get("/api/projects/place")).json()["canvas"]["nodes"]}
    assert paths == {"files/source.pdf"}
    assert (root / "files" / "a.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"
    assert (root / "files" / "b.py").read_text(encoding="utf-8") == "print(1)\n"
    assert (root / "canvas.json").read_bytes() == canvas_before
