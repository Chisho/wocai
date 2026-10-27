"""Phase 4's exit criterion (SPEC §15): undo an entire Assistant turn; undo
an edit made in VS Code. Both through the real HTTP API with the real store,
watcher, run manager, the Assistant's loop and toolset and real files; only
the Assistant's model and Copilot are faked. No token is spent."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from tests.copilot_helpers import finish_stage, write
from tests.fake_llm import ScriptedModel, from_last_result, say, tool
from tests.phase_harness import agent_stages, drain, make_world, settle

SOUL = "# extractor\n\nYou pull the items out of whatever you are handed.\n"


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.relative_to(root).as_posix().startswith(("history/", "assistant/"))
    }


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for w in make_world(tmp_path, monkeypatch, "phase4", watch=True):
        yield w


async def wait_for(predicate, timeout=6.0):
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if await predicate():
            return True
        await asyncio.sleep(0.05)
    return False


def build_script(ids: dict) -> list:
    def remember(snapshot: dict):
        ids["agent"] = snapshot["agents"]["extractor"]["node_id"]
        ids["input"] = next(n["id"] for n in snapshot["nodes"] if n["type"] == "input")
        return tool("update_node", node_id=ids["agent"], model="fake-agent")

    return [
        tool("add_node", type="agent", name="extractor"),
        tool("add_node", type="stage", agent="extractor", name="extract"),
        tool("add_node", type="stage", agent="extractor", name="classify"),
        tool("add_node", type="stage", agent="extractor", name="report"),
        tool("write_file", path="agents/extractor/soul.md", text=SOUL),
        tool("get_canvas"),
        from_last_result(remember),
        lambda messages: tool("connect", source=ids["input"], target=ids["agent"], type="data_in"),
    ]


async def test_undo_an_entire_assistant_turn_then_redo_it(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "phase4"
    before = tree(root)
    canvas_before = (root / "canvas.json").read_bytes()
    ids: dict = {}
    adapters["fake-assistant"] = ScriptedModel(build_script(ids) + [say("Built extractor with 3 stages and wired it.")])
    queue = app.state.hub.subscribe("phase4")

    turn_id = (await http.post("/api/projects/phase4/assistant/turns", json={"text": "add an extractor agent wired to this PDF"})).json()["turn_id"]
    await settle(app)
    after = tree(root)
    assert after != before and (root / "agents/extractor/workflow/30-report").is_dir()

    undone = await http.post("/api/projects/phase4/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    entry = undone.json()["entry"]
    assert entry["command"] == "Revert" and len(entry["undo_of"]) >= 7
    assert tree(root) == before
    assert (root / "canvas.json").read_bytes() == canvas_before

    # the conversation is still on record — the transcript is not part of the transaction
    turns = (await http.get("/api/projects/phase4/assistant/turns")).json()["turns"]
    assert [t["turn_id"] for t in turns] == [turn_id] and turns[0]["status"] == "finished"
    assert "## Turn 1" in (root / "assistant" / "transcript.md").read_text(encoding="utf-8")

    frames = drain(queue)
    history = [f for f in frames if f["type"] == "history.changed"]
    assert history and history[-1]["payload"]["entry"]["command"] == "Revert"
    assert history[-1]["author"] == {"kind": "user", "id": "local"}
    assert any(f["type"] == "canvas.changed" and f["author"]["kind"] == "user" for f in frames)

    redone = await http.post("/api/projects/phase4/history/redo", json={})
    assert redone.status_code == 200, redone.text
    assert tree(root) == after
    assert sorted(p.name for p in (root / "agents/extractor/workflow").iterdir()) == ["10-extract", "20-classify", "30-report"]
    app.state.hub.unsubscribe("phase4", queue)


async def test_undo_a_turn_whose_agent_ran_needs_the_run_deleted_first(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "phase4"
    before = tree(root)
    ids: dict = {}
    adapters["fake-assistant"] = ScriptedModel(build_script(ids) + [
        tool("start_run", agent="extractor"),
        from_last_result(lambda run: tool("wait_for_run", agent="extractor", run_id=run["run_id"], timeout_s=60)),
        say("Built and ran it."),
    ])
    agent_stages(
        tmp_path,
        [write("{run_dir}/10-items.csv", "a\nb\n"), *finish_stage("{run_dir}/10-items.csv", report="Two items.")],
        [write("{run_dir}/20-classes.md", "none\n"), *finish_stage("{run_dir}/20-classes.md", report="Nothing to classify.")],
        [write("{run_dir}/report.md", "# Report\n"), *finish_stage("{run_dir}/report.md", report="Reported.")],
    )
    turn_id = (await http.post("/api/projects/phase4/assistant/turns", json={"text": "build and run"})).json()["turn_id"]
    await settle(app)
    run_id = (await http.get("/api/projects/phase4/agents/extractor/runs")).json()["runs"][0]["run_id"]

    refused = await http.post("/api/projects/phase4/history/undo-turn", json={"turn_id": turn_id})
    assert refused.status_code == 409, refused.text
    body = refused.json()["error"]
    assert body["code"] == "history_conflict"
    conflicts = json.loads(body["detail"])
    assert any(c["target"] == "agents/extractor/runs" for c in conflicts)

    assert (await http.delete(f"/api/projects/phase4/agents/extractor/runs/{run_id}")).status_code == 200
    undone = await http.post("/api/projects/phase4/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert tree(root) == before
    turns = (await http.get("/api/projects/phase4/assistant/turns")).json()["turns"]
    assert turns[0]["turn_id"] == turn_id
    history = (await http.get("/api/projects/phase4/history")).json()["entries"]
    run_entries = [e for e in history if e["author"]["kind"] == "agent_run"]
    assert run_entries and all(not e["reversible"] for e in run_entries)


async def test_undo_an_edit_made_in_vs_code(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "phase4"
    await http.post("/api/projects/phase4/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
    await http.post("/api/projects/phase4/agents/extractor/stages", json={"name": "extract"})
    rules = root / "agents/extractor/workflow/10-extract/rules.md"
    old = rules.read_bytes()
    queue = app.state.hub.subscribe("phase4")

    # "VS Code": a write straight to disk, not through the API
    rules.write_bytes(b"# Stage 10 \xe2\x80\x94 extract\n\nEdited outside the app.\n")

    async def has_disk_edit():
        entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
        return any(e["author"]["kind"] == "disk_edit" for e in entries)

    assert await wait_for(has_disk_edit), "the watcher did not record the edit"
    entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
    edit = next(e for e in entries if e["author"]["kind"] == "disk_edit")
    assert edit["paths"] == ["agents/extractor/workflow/10-extract/rules.md"] and edit["reversible"]
    blob = app.state.store.history("phase4").blobs.get(app.state.store.history("phase4").by_id[edit["id"]].files[-1].before)
    assert blob == old
    frames = drain(queue)
    assert any(f["type"] == "file.changed" and f["payload"]["path"] == edit["paths"][0] for f in frames)

    undone = await http.post("/api/projects/phase4/history/undo", json={"expect": edit["id"]})
    assert undone.status_code == 200, undone.text
    assert rules.read_bytes() == old
    frames = drain(queue)
    assert any(f["type"] == "file.changed" for f in frames) and any(f["type"] == "history.changed" for f in frames)

    await asyncio.sleep(1.2)   # the undo's own write must not echo back as a new disk edit
    entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
    assert sum(1 for e in entries if e["author"]["kind"] == "disk_edit") == 1

    # delete on disk → the node reads missing; undo → ok again
    rules.unlink()

    async def is_missing():
        # The view stats disk, so it says "missing" inside the watcher's
        # debounce window; the UI learns it from the watcher's own broadcast,
        # which lands with the entry. Wait for that, as the UI does — an undo
        # pressed before the deletion is recorded is a conflict by design.
        view = (await http.get("/api/projects/phase4")).json()
        entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
        recorded = sum(1 for e in entries if e["author"]["kind"] == "disk_edit") == 2
        return recorded and any(n["type"] == "stage" and n["status"] == "missing" for n in view["canvas"]["nodes"])

    assert await wait_for(is_missing)
    assert (await http.post("/api/projects/phase4/history/undo", json={})).status_code == 200
    assert rules.read_bytes() == old
    view = (await http.get("/api/projects/phase4")).json()
    assert all(n["status"] == "ok" for n in view["canvas"]["nodes"] if n["type"] == "stage")
    app.state.hub.unsubscribe("phase4", queue)

    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            assert b"sk-phase3-must-not-leak" not in path.read_bytes()
