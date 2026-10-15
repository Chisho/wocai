"""TASK-078 (CR-012): an Assistant turn puts files that are already in the
project on the canvas, through the real HTTP API and the real store. One
history entry per node, authored by the turn; one undo of the turn takes
the nodes away and leaves every file. Only the Assistant's model is faked."""

from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, from_last_result, say, tool
from tests.phase_harness import make_world, settle


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for w in make_world(tmp_path, monkeypatch, "place", watch=False):
        yield w


async def test_a_turn_places_files_and_wires_them_and_one_undo_takes_the_nodes_away(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "place"
    (root / "files" / "a.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (root / "files" / "b.py").write_text("print(1)\n", encoding="utf-8")
    canvas_before = (root / "canvas.json").read_bytes()
    ids: dict = {}

    def wire(snapshot: dict):
        by_path = {n["path"]: n for n in snapshot["nodes"]}
        ids.update(by_path)
        assert "files/a.csv" not in snapshot["not_on_canvas"]
        return tool("connect", source=by_path["files/a.csv"]["id"], target=by_path["agents/extractor"]["id"], type="data_in")

    adapters["fake-assistant"] = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor"),
            tool("write_file", path="agents/extractor/workspace/helper.py", text="print(2)\n"),
            tool("add_node", type="input", path="files/a.csv"),
            tool("add_node", type="input", path="files/b.py", position={"x": 5, "y": 6}),
            tool("add_node", type="input", path="agents/extractor/workspace/helper.py"),
            tool("get_canvas"),
            from_last_result(wire),
            say("Put the two files and the helper script on the canvas and wired the CSV."),
        ]
    )
    turn_id = (await http.post("/api/projects/place/assistant/turns", json={"text": "place my files"})).json()["turn_id"]
    await settle(app)

    turn = (await http.get("/api/projects/place/assistant/turns")).json()["turns"][0]
    assert turn["status"] == "finished"
    assert [c["command"] for c in turn["changes"]].count("PlaceFile") == 3
    assert all(step["is_error"] is False for step in turn["steps"] if step["kind"] == "tool_result")

    nodes = {path: (await http.get("/api/projects/place")).json()["canvas"]["nodes"] for path in ["x"]}["x"]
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
