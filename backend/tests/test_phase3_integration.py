"""Phase 3's exit criterion (SPEC §15), with the fake Copilot.

Two flows, both through the real HTTP API with the real store, run manager,
the Assistant service and toolset, the Copilot runner, the `wocai` command,
real subprocesses and real files. The fake Copilot plays the Assistant
(copilot-local design §8.3) and the agent (§8.2): a turn runs `wocai`
commands in its shell and edits files with its own file tool. No Copilot
request is spent.
"""

import json
from pathlib import Path

import pytest

from tests.copilot_helpers import fail_stage, final, finish_stage, shell, write
from tests.phase_harness import copilot_starts, drain, make_world, settle, with_wocai

BROKEN = "import sys\nrows = ['a', 'b']\nopen(sys.argv[1] + '/10-items.csv', 'w').write(rows)\n"
FIXED = (
    "import sys\nrows = ['a', 'b']\n"
    "open(sys.argv[1] + '/10-items.csv', 'w', newline='\\n').write('\\n'.join(rows) + '\\n')\n"
    "print('count.py wrote', len(rows), 'rows')\n"
)

SOUL = "# extractor\n\nYou pull the items out of whatever you are handed.\n"
RULES_10 = "# Stage 10 — extract\n\nWrite 10-items.csv, one item per line.\n\nDone when 10-items.csv exists in the run folder.\n"

BUILD = """\
wocai("add-node", "--type", "agent", "--name", "extractor")
for name in ("extract", "classify", "report"):
    wocai("add-node", "--type", "stage", "--agent", "extractor", "--name", name)
"""

WIRE_AND_RUN = """\
canvas = wocai("get-canvas")
agent = canvas["agents"]["extractor"]["node_id"]
source = next(node["id"] for node in canvas["nodes"] if node["type"] == "input")
wocai("update-node", "--node-id", agent, "--model", "fake-agent")
wocai("connect", "--source", source, "--target", agent, "--type", "data_in")
wocai("update-node", "--node-id", agent, "--outputs", json_file([{"name": "report.md"}]))
run = wocai("start-run", "--agent", "extractor")
done = wocai("wait-for-run", "--agent", "extractor", "--run-id", run["run_id"], "--timeout-s", "60")
print(done["status"], done["report"])
"""


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for w in make_world(tmp_path, monkeypatch, "phase3"):
        yield w


async def test_add_an_extractor_agent_wired_to_this_pdf_and_run_it(world):
    http, app, tmp_path = world
    copilot_starts(
        tmp_path,
        # The turn: the structure with wocai, the soul and the rules with
        # its own file tool, then the wiring and the run.
        [
            with_wocai(BUILD),
            write("agents/extractor/soul.md", SOUL),
            write("agents/extractor/workflow/10-extract/rules.md", RULES_10),
            with_wocai(WIRE_AND_RUN),
            final("Built extractor with 3 stages, wired source.pdf, ran it: report.md is on the canvas."),
        ],
        # The three stages of the run that the turn starts.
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
    queue = app.state.hub.subscribe("phase3")

    started = await http.post(
        "/api/projects/phase3/assistant/turns",
        json={"text": "add an extractor agent wired to this PDF and run it"},
    )
    assert started.status_code == 200, started.text
    turn_id = started.json()["turn_id"]
    await settle(app)

    # 1. The turn finished with the reply Copilot ended on.
    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    turn = next(t for t in turns if t["turn_id"] == turn_id)
    assert turn["status"] == "finished", turn["reason"]
    assert turn["reply_text"].startswith("Built extractor with 3 stages")

    # 2. The changes and the changelog say what happened: the wocai commands
    #    and the two files that Copilot wrote itself.
    commands = [c["command"] for c in turn["changes"]]
    assert commands.count("CreateAgent") == 1 and commands.count("CreateStage") == 3
    assert commands.count("WriteFile") == 2 and commands.count("Connect") == 1
    # One UpdateAgentSettings for the model, one for the output template.
    assert commands.count("UpdateAgentSettings") == 2 and "start_run" in commands
    assert "added Agent 'extractor' + 3 stages" in turn["changelog"]
    assert "wired source.pdf → extractor" in turn["changelog"]
    assert "wrote soul.md, rules.md" in turn["changelog"]

    # 3. The run really ran, with the fake Copilot, and its output landed: the
    #    Assistant declared report.md in the output template itself, through
    #    update-node, before running — an Output is derived when the canvas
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
    assert (workflow / "10-extract/rules.md").read_text(encoding="utf-8") == RULES_10

    # 4. The transcript is on disk, the human copy and the machine copy, and
    #    the prompt file of the turn.
    assistant_dir = tmp_path / "projects/phase3/assistant"
    assert "## Turn 1" in (assistant_dir / "transcript.md").read_text(encoding="utf-8")
    # The `running` record `start` writes going in, and the terminal one
    # `_finish` writes coming out — but exactly one is terminal.
    lines = (assistant_dir / "transcript.jsonl").read_text(encoding="utf-8").strip().splitlines()
    terminal = [line for line in lines if json.loads(line)["status"] != "running"]
    assert len(terminal) == 1
    prompt = (assistant_dir / "turns" / f"{turn_id}.md").read_text(encoding="utf-8")
    assert "add an extractor agent wired to this PDF and run it" in prompt
    assert '"files/source.pdf"' in prompt

    # 5. Every canvas change the Assistant made is authored by THIS turn; the
    #    run's own writes are authored by the run. Phase 4 groups on exactly this.
    canvas_authors = {(f["author"]["kind"], f["author"]["id"]) for f in frames if f["type"] == "canvas.changed"}
    assert ("assistant", turn_id) in canvas_authors
    assert any(kind == "agent_run" for kind, _ in canvas_authors)
    assert not any(kind == "user" for kind, _ in canvas_authors)
    assistant_frames = [f for f in frames if f["type"] == "assistant.changed"]
    assert assistant_frames[0]["payload"]["status"] == "running"
    assert assistant_frames[-1]["payload"]["status"] == "finished"
    assert any(s["kind"] == "tool_result" for s in assistant_frames[-1]["payload"]["steps"])
    soul_entries = [
        e for e in app.state.store.history("phase3").entries
        if "agents/extractor/soul.md" in e.paths and e.command == "ReconcileDiskChange"
    ]
    assert [(e.author.kind, e.author.id) for e in soul_entries] == [("assistant", turn_id)]

    # 6. The agent was told its stage, not the Assistant's job: the prompt
    #    of each stage names its rules and the two ways to end it.
    run_folder = tmp_path / "projects/phase3/agents/extractor/runs" / runs[0]["run_id"]
    first = (run_folder / "10-extract/prompt.md").read_text(encoding="utf-8")
    assert "Write 10-items.csv, one item per line." in first
    assert "wocai finish-stage" in first and "add_node" not in first


async def test_look_at_what_failed_and_fix_it(world):
    http, app, tmp_path = world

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
    # attempt 1: run the attached script as-is, it crashes, give up
    copilot_starts(
        tmp_path,
        [
            shell("python", attached, "{run_dir}"),
            *fail_stage("ran count.py as attached; TypeError on write(rows)", "a count.py that joins the rows"),
        ],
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

    copilot_starts(
        tmp_path,
        # The turn: look at the run, fix the attached script with its own
        # file tool, resume from the failed stage and wait.
        [
            with_wocai('print(wocai("get-run-status", "--agent", "extractor")["status"])'),
            write(script_path, FIXED),
            with_wocai(
                f'wocai("resume-run", "--agent", "extractor", "--run-id", "{run_id}")\n'
                f'wocai("wait-for-run", "--agent", "extractor", "--run-id", "{run_id}", "--timeout-s", "60")\n'
            ),
            final(
                "Stage 10 failed because count.py passed a list to write(). I fixed the attached "
                "script and re-ran from stage 10; the run finished."
            ),
        ],
        # attempt 2, after the Assistant fixed the attached script
        [
            shell("python", attached, "{run_dir}"),
            *finish_stage("{run_dir}/10-items.csv", report="count.py wrote two rows."),
        ],
        [write("{run_dir}/report.md", "# Report\n\n2 items.\n"), *finish_stage("{run_dir}/report.md", report="Reported.")],
    )

    turn = await http.post("/api/projects/phase3/assistant/turns", json={"text": "look at what failed and fix it"})
    assert turn.status_code == 200, turn.text
    await settle(app)

    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    done = turns[-1]
    assert done["status"] == "finished", done["reason"]
    writes = [c for c in done["changes"] if c["command"] == "WriteFile"]
    assert [c["paths"] for c in writes] == [[script_path]]
    assert "resumed run" in done["changelog"]

    final_run = (await http.get(f"/api/projects/phase3/agents/extractor/runs/{run_id}")).json()
    assert final_run["status"] == "finished"
    assert final_run["stages"][0]["attempts"] == 2

    report = (tmp_path / "projects/phase3" / run_folder / "run-report.md").read_text(encoding="utf-8")
    assert report.count("## Stage 10 —") == 2 and "(FAILED)" in report
    # Positive proof the attached script, as the Assistant fixed it, ran in
    # place (BUG-008): its own output line, and the file it made.
    assert "count.py wrote 2 rows" in log_file.read_text(encoding="utf-8")
    assert (tmp_path / "projects/phase3" / run_folder / "10-items.csv").read_text(encoding="utf-8") == "a\nb\n"
    assert (tmp_path / "projects/phase3" / script_path).read_text(encoding="utf-8") == FIXED
