"""Phase 3's exit criterion (SPEC §15), under the fake LLM.

Two flows, both through the real HTTP API with the real store, run manager,
the Assistant's loop and toolset, the Copilot runner, real subprocesses and
real files. A scripted model plays the Assistant; the fake Copilot plays the
agent (copilot-local design §8.2). No token is spent.
"""

import json
from pathlib import Path

import pytest

from tests.copilot_helpers import fail_stage, finish_stage, shell, write
from tests.fake_llm import ScriptedModel, from_last_result, say, tool
from tests.phase_harness import agent_stages, drain, make_world, settle

BROKEN = "import sys\nrows = ['a', 'b']\nopen(sys.argv[1] + '/10-items.csv', 'w').write(rows)\n"
FIXED = (
    "import sys\nrows = ['a', 'b']\n"
    "open(sys.argv[1] + '/10-items.csv', 'w', newline='\\n').write('\\n'.join(rows) + '\\n')\n"
    "print('count.py wrote', len(rows), 'rows')\n"
)

SOUL = "# extractor\n\nYou pull the items out of whatever you are handed.\n"
RULES_10 = "# Stage 10 — extract\n\nWrite 10-items.csv, one item per line.\n\nDone when 10-items.csv exists in the run folder.\n"


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for w in make_world(tmp_path, monkeypatch, "phase3"):
        yield w


async def test_add_an_extractor_agent_wired_to_this_pdf_and_run_it(world):
    http, app, adapters, tmp_path = world
    ids: dict[str, str] = {}

    def remember_agent(snapshot: dict):
        ids["agent"] = snapshot["agents"]["extractor"]["node_id"]
        ids["input"] = next(n["id"] for n in snapshot["nodes"] if n["type"] == "input")
        return tool("update_node", node_id=ids["agent"], model="fake-agent")

    assistant = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor"),
            tool("add_node", type="stage", agent="extractor", name="extract"),
            tool("add_node", type="stage", agent="extractor", name="classify"),
            tool("add_node", type="stage", agent="extractor", name="report"),
            tool("write_file", path="agents/extractor/soul.md", text=SOUL),
            tool("write_file", path="agents/extractor/workflow/10-extract/rules.md", text=RULES_10),
            tool("get_canvas"),
            from_last_result(remember_agent),
            lambda messages: tool("connect", source=ids["input"], target=ids["agent"], type="data_in"),
            lambda messages: tool(
                "update_node", node_id=ids["agent"], outputs=[{"name": "report.md"}]
            ),
            tool("start_run", agent="extractor"),
            from_last_result(lambda run: tool("wait_for_run", agent="extractor", run_id=run["run_id"], timeout_s=60)),
            from_last_result(lambda run: tool("read_file", path=run["report"])),
            say("Built extractor with 3 stages, wired source.pdf, ran it: report.md is on the canvas."),
        ]
    )
    agent_stages(
        tmp_path,
        [write("{run_dir}/10-items.csv", "a\nb\n"), *finish_stage("{run_dir}/10-items.csv", report="Two items.")],
        [
            write("{run_dir}/20-classes.md", "none\n"),
            *finish_stage("{run_dir}/20-classes.md", report="Nothing to classify in this fixture."),
        ],
        [
            write("{run_dir}/report.md", "# Report\n\n2 items.\n"),
            *finish_stage("{run_dir}/report.md", report="Reported on 2 items."),
        ],
    )
    adapters["fake-assistant"] = assistant
    queue = app.state.hub.subscribe("phase3")

    started = await http.post(
        "/api/projects/phase3/assistant/turns",
        json={"text": "add an extractor agent wired to this PDF and run it"},
    )
    assert started.status_code == 200, started.text
    turn_id = started.json()["turn_id"]
    await settle(app)

    # 1. The turn finished with the reply the script ended on.
    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    turn = next(t for t in turns if t["turn_id"] == turn_id)
    assert turn["status"] == "finished", turn["reason"]
    assert turn["reply_text"].startswith("Built extractor with 3 stages")

    # 2. The changes and the changelog say what happened.
    commands = [c["command"] for c in turn["changes"]]
    assert commands.count("CreateAgent") == 1 and commands.count("CreateStage") == 3
    assert commands.count("WriteFile") == 2 and commands.count("Connect") == 1
    # One UpdateAgentSettings for the model, one for the output template.
    assert commands.count("UpdateAgentSettings") == 2 and "start_run" in commands
    assert "added Agent 'extractor' + 3 stages" in turn["changelog"]
    assert "wired source.pdf → extractor" in turn["changelog"]

    # 3. The run really ran, with the fake Copilot, and its output landed: the
    #    Assistant declared report.md in the output template itself, through
    #    update_node, before running — an Output is derived when the canvas
    #    is read, and resolves to the run that produced it.
    runs = (await http.get("/api/projects/phase3/agents/extractor/runs")).json()["runs"]
    assert len(runs) == 1 and runs[0]["status"] == "finished"
    frames = drain(queue)
    app.state.hub.unsubscribe("phase3", queue)
    view = (await http.get("/api/projects/phase3")).json()
    outputs = {n["resolved_path"]: n["status"] for n in view["canvas"]["nodes"] if n["type"] == "output"}
    assert outputs == {f"agents/extractor/runs/{runs[0]['run_id']}/report.md": "ok"}
    workflow = tmp_path / "projects/phase3/agents/extractor/workflow"
    assert sorted(p.name for p in workflow.iterdir()) == ["10-extract", "20-classify", "30-report"]

    # 4. The transcript is on disk, the human copy and the machine copy.
    assistant_dir = tmp_path / "projects/phase3/assistant"
    assert "## Turn 1" in (assistant_dir / "transcript.md").read_text(encoding="utf-8")
    # Two lines now: the `running` record `start` writes going in, and the
    # terminal one `_finish` writes coming out — but exactly one is terminal.
    lines = (assistant_dir / "transcript.jsonl").read_text(encoding="utf-8").strip().splitlines()
    terminal = [line for line in lines if json.loads(line)["status"] != "running"]
    assert len(terminal) == 1

    # 5. Every canvas change the Assistant made is authored by THIS turn; the
    #    run's own writes are authored by the run. Phase 4 groups on exactly this.
    canvas_authors = {(f["author"]["kind"], f["author"]["id"]) for f in frames if f["type"] == "canvas.changed"}
    assert ("assistant", turn_id) in canvas_authors
    assert any(kind == "agent_run" for kind, _ in canvas_authors)
    assert not any(kind == "user" for kind, _ in canvas_authors)
    assistant_frames = [f for f in frames if f["type"] == "assistant.changed"]
    assert assistant_frames[0]["payload"]["status"] == "running"
    assert assistant_frames[-1]["payload"]["status"] == "finished"
    assert any(s["kind"] == "tool_call" for s in assistant_frames[-1]["payload"]["steps"])

    # 6. The agent was told its stage, not the Assistant's job: the prompt
    #    of each stage names its rules and the two ways to end it.
    run_folder = tmp_path / "projects/phase3/agents/extractor/runs" / runs[0]["run_id"]
    first = (run_folder / "10-extract/prompt.md").read_text(encoding="utf-8")
    assert "Write 10-items.csv, one item per line." in first
    assert "wocai finish-stage" in first and "add_node" not in first

    # 7. No secret anywhere in the project folder.
    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            text = path.read_text(errors="ignore")
            assert "api_key" not in text
            assert "sk-phase3-must-not-leak" not in text


async def test_look_at_what_failed_and_fix_it(world):
    http, app, adapters, tmp_path = world

    # Build the agent through the API, with a defective script attached to
    # stage 10 — the Phase 2 live exit test's count.py, in miniature.
    agent_node = (await http.post("/api/projects/phase3/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})).json()["node_id"]
    await http.post("/api/projects/phase3/agents/extractor/stages", json={"name": "extract"})
    await http.post("/api/projects/phase3/agents/extractor/stages", json={"name": "report"})
    await http.post("/api/projects/phase3/scripts", json={"owner": "agents/extractor/workflow/10-extract/scripts", "name": "count", "position": {"x": 0, "y": 100}})
    script_path = "agents/extractor/workflow/10-extract/scripts/count.py"
    await http.put(f"/api/projects/phase3/file?path={script_path}", json={"text": BROKEN})
    await http.patch("/api/projects/phase3/agents/extractor/settings", json={"model": "fake-agent"})
    input_id = next(n["id"] for n in (await http.get("/api/projects/phase3")).json()["canvas"]["nodes"] if n["type"] == "input")
    await http.post("/api/projects/phase3/edges", json={"source": input_id, "target": agent_node, "type": "data_in"})

    # The attached script, run in place: from the run folder, it is two
    # folders up and then in the workflow.
    attached = "{run_dir}/../../workflow/10-extract/scripts/count.py"
    agent_stages(
        tmp_path,
        # attempt 1: run the attached script as-is, it crashes, give up
        [
            shell("python", attached, "{run_dir}"),
            *fail_stage("ran count.py as attached; TypeError on write(rows)", "a count.py that joins the rows"),
        ],
        # attempt 2, after the Assistant fixed the attached script
        [
            shell("python", attached, "{run_dir}"),
            *finish_stage("{run_dir}/10-items.csv", report="count.py wrote two rows."),
        ],
        [write("{run_dir}/report.md", "# Report\n\n2 items.\n"), *finish_stage("{run_dir}/report.md", report="Reported.")],
    )
    started = await http.post("/api/projects/phase3/agents/extractor/runs")
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    await settle(app)
    failed = (await http.get(f"/api/projects/phase3/agents/extractor/runs/{run_id}")).json()
    assert failed["status"] == "failed"
    run_folder = f"agents/extractor/runs/{run_id}"
    log_file = tmp_path / "projects/phase3" / run_folder / "run.log"
    assert "TypeError" in log_file.read_text(encoding="utf-8"), "the planted crash did not happen"

    assistant = ScriptedModel(
        [
            tool("get_run_status", agent="extractor"),
            tool("read_file", path=f"{run_folder}/run-report.md"),
            tool("read_file", path=f"{run_folder}/run.log", tail=True),
            tool("read_file", path=script_path),
            tool("write_file", path=script_path, text=FIXED),
            tool("resume_run", agent="extractor", run_id=run_id),
            tool("wait_for_run", agent="extractor", run_id=run_id, timeout_s=60),
            say("Stage 10 failed because count.py passed a list to write(). I fixed the attached script and re-ran from stage 10; the run finished."),
        ]
    )
    adapters["fake-assistant"] = assistant

    turn = await http.post("/api/projects/phase3/assistant/turns", json={"text": "look at what failed and fix it"})
    assert turn.status_code == 200, turn.text
    await settle(app)

    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    done = turns[-1]
    assert done["status"] == "finished", done["reason"]
    writes = [c for c in done["changes"] if c["command"] == "WriteFile"]
    assert [c["paths"] for c in writes] == [[script_path]]
    assert "resumed run" in done["changelog"]

    final = (await http.get(f"/api/projects/phase3/agents/extractor/runs/{run_id}")).json()
    assert final["status"] == "finished"
    assert final["stages"][0]["attempts"] == 2

    report = (tmp_path / "projects/phase3" / run_folder / "run-report.md").read_text(encoding="utf-8")
    assert report.count("## Stage 10 —") == 2 and "(FAILED)" in report
    # Positive proof the attached script, as the Assistant fixed it, ran in
    # place (BUG-008): its own output line, and the file it made.
    assert "count.py wrote 2 rows" in log_file.read_text(encoding="utf-8")
    assert (tmp_path / "projects/phase3" / run_folder / "10-items.csv").read_text(encoding="utf-8") == "a\nb\n"
    assert (tmp_path / "projects/phase3" / script_path).read_text(encoding="utf-8") == FIXED


async def test_the_assistant_remembers_across_turns_and_projects(world):
    """TASK-048: a project fact is one project's, undone with its turn; an
    app fact is every project's and lives in config/, never in a project."""
    http, app, adapters, tmp_path = world
    project_fact = "stage 20 must not invent categories"
    app_fact = "the user prefers short replies"

    first = ScriptedModel(
        [
            tool("remember", scope="project", fact=project_fact),
            tool("remember", scope="app", fact=app_fact),
            say("noted"),
        ]
    )
    adapters["fake-assistant"] = first
    started = await http.post("/api/projects/phase3/assistant/turns", json={"text": "remember these"})
    assert started.status_code == 200, started.text
    turn_id = started.json()["turn_id"]
    await settle(app)
    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    done = next(t for t in turns if t["turn_id"] == turn_id)
    assert done["status"] == "finished", done["reason"]
    assert "remembered" in done["changelog"]
    memory = tmp_path / "projects/phase3/assistant/memory.md"
    assert project_fact in memory.read_text(encoding="utf-8")
    app_memory = tmp_path / "config/users/local/assistant-memory.md"
    assert app_fact in app_memory.read_text(encoding="utf-8")
    assert app_fact not in memory.read_text(encoding="utf-8")

    # Turn 2, same project: both facts are in the system message.
    second = ScriptedModel([say("ok")])
    adapters["fake-assistant"] = second
    await http.post("/api/projects/phase3/assistant/turns", json={"text": "anything"})
    await settle(app)
    system = second.calls[0][0].content or ""
    assert "What you remember (app-wide, from every project):" in system
    assert "What you remember about this project:" in system
    assert project_fact in system and app_fact in system

    # A turn in a second project: the app fact only.
    assert (await http.post("/api/projects", json={"name": "other"})).status_code == 200
    third = ScriptedModel([say("ok")])
    adapters["fake-assistant"] = third
    await http.post("/api/projects/other/assistant/turns", json={"text": "anything"})
    await settle(app)
    system = third.calls[0][0].content or ""
    assert app_fact in system and project_fact not in system
    assert not (tmp_path / "projects/other/assistant/memory.md").exists()

    # Undo turn 1: the project file goes, the app fact stays.
    undone = await http.post("/api/projects/phase3/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert not memory.exists()
    assert app_fact in app_memory.read_text(encoding="utf-8")
    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            assert "sk-phase3-must-not-leak" not in path.read_text(errors="ignore")
