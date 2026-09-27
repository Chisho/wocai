import json
from pathlib import Path

import pytest

from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    UpdateAgentSettings,
)
from wocai.store.history import BlobStore
from wocai.store.scaffold import scaffold_agent, scaffold_project, scaffold_stage
from wocai.store.store import ProjectStore
from wocai.store.tx import Tx


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    scaffold_project(root)
    return root


def tx(project: Path) -> Tx:
    """Scaffolding writes through the recording facade, as apply() does."""
    return Tx(root=project, blobs=BlobStore(project), capture=True, blob_cap=1024)


def test_a_new_project_has_the_five_top_level_entries(project):
    assert sorted(p.name for p in project.iterdir()) == [
        "agents",
        "canvas.json",
        "environment",
        "files",
        "history",
    ]


def test_a_new_project_has_the_default_requirements_in(tmp_path):
    scaffold_project(tmp_path / "p")
    assert (tmp_path / "p/environment/requirements.in").read_text() == "numpy\npandas\nopenpyxl\npillow\npypdf\n"


def test_scaffolding_keeps_an_existing_requirements_in(tmp_path):
    (tmp_path / "p/environment").mkdir(parents=True)
    (tmp_path / "p/environment/requirements.in").write_text("tinyprint\n")
    scaffold_project(tmp_path / "p")
    assert (tmp_path / "p/environment/requirements.in").read_text() == "tinyprint\n"


def test_a_new_project_starts_with_an_empty_canvas(project):
    canvas = read_canvas(project)
    assert canvas.version == 2
    assert canvas.nodes == [] and canvas.edges == []


def test_a_new_agent_has_a_soul_a_config_a_workflow_and_a_workspace(project):
    scaffold_agent(tx(project), "extractor")
    agent = project / "agents" / "extractor"
    assert (agent / "soul.md").is_file()
    assert (agent / "agent.json").is_file()
    assert (agent / "workflow").is_dir()
    assert (agent / "workspace").is_dir()
    assert (agent / "runs").is_dir()


def test_the_soul_stub_names_the_agent_and_carries_no_todo_marker(project):
    scaffold_agent(tx(project), "extractor")
    soul = (project / "agents" / "extractor" / "soul.md").read_text(encoding="utf-8")
    assert soul.startswith("# extractor")
    assert "{{TODO" not in soul


def test_the_agent_config_records_no_model_no_budgets_and_no_outputs_yet(project):
    scaffold_agent(tx(project), "extractor")
    config = json.loads((project / "agents" / "extractor" / "agent.json").read_text(encoding="utf-8"))
    assert config == {
        "model": None,
        "budgets": {"stage_token_budget": None, "max_iterations": None},
        "outputs": [],
    }


def test_a_new_stage_has_rules_and_a_scripts_folder(project):
    scaffold_agent(tx(project), "extractor")
    scaffold_stage(tx(project), "extractor", "10-extract", "extract", [])
    stage = project / "agents" / "extractor" / "workflow" / "10-extract"
    assert (stage / "rules.md").is_file()
    assert (stage / "scripts").is_dir()


def test_the_rules_stub_titles_the_stage_and_carries_no_todo_marker(project):
    scaffold_agent(tx(project), "extractor")
    scaffold_stage(tx(project), "extractor", "10-extract", "extract", [])
    rules = (
        project / "agents" / "extractor" / "workflow" / "10-extract" / "rules.md"
    ).read_text(encoding="utf-8")
    assert rules.startswith("# Stage 10 — extract")
    assert "{{TODO" not in rules


def test_generated_files_use_lf_line_endings_on_every_platform(project):
    """SPEC §3: a project folder travels between machines. Its line endings
    must not depend on which OS scaffolded it."""
    scaffold_agent(tx(project), "extractor")
    scaffold_stage(tx(project), "extractor", "10-extract", "extract", [])
    for relative in (
        "canvas.json",
        "agents/extractor/soul.md",
        "agents/extractor/agent.json",
        "agents/extractor/workflow/10-extract/rules.md",
    ):
        raw = (project / relative).read_bytes()
        assert b"\r\n" not in raw, f"{relative} was written with CRLF"


def test_the_rules_stub_done_when_names_the_output_templates_files(project):
    """BUG-033: a "Done when" naming index.md against a template naming
    10-index.md cost a live run an amendment and a retry. The stub starts
    out naming the template's files."""
    scaffold_agent(tx(project), "extractor")
    scaffold_stage(tx(project), "extractor", "10-extract", "extract", ["10-index.md", "out/items.csv"])
    rules = (
        project / "agents" / "extractor" / "workflow" / "10-extract" / "rules.md"
    ).read_text(encoding="utf-8")
    done_when = rules.split("## Done when\n")[1]
    assert "`10-index.md`, `out/items.csv`" in done_when
    assert "finish_stage" in done_when


def test_with_no_template_the_done_when_says_to_declare_the_file(project):
    scaffold_agent(tx(project), "extractor")
    scaffold_stage(tx(project), "extractor", "10-extract", "extract", [])
    rules = (
        project / "agents" / "extractor" / "workflow" / "10-extract" / "rules.md"
    ).read_text(encoding="utf-8")
    assert "declares no file yet" in rules.split("## Done when\n")[1]


async def test_a_stage_added_through_the_store_names_the_agents_template(tmp_path: Path):
    store = ProjectStore(projects_root=tmp_path)
    await store.apply(CreateProject(name="demo"), Author())
    await store.apply(
        CreateAgent(project="demo", name="unpacker", position=Position(x=0, y=0)), Author()
    )
    await store.apply(
        UpdateAgentSettings(project="demo", agent="unpacker", outputs=[{"name": "10-index.md"}]),
        Author(),
    )
    await store.apply(CreateStage(project="demo", agent="unpacker", name="extract"), Author())
    rules = store.read_file("demo", "agents/unpacker/workflow/10-extract/rules.md").text
    assert "`10-index.md`" in rules.split("## Done when\n")[1]


def test_scaffolding_does_not_overwrite_an_existing_soul(project):
    scaffold_agent(tx(project), "extractor")
    soul = project / "agents" / "extractor" / "soul.md"
    soul.write_text("hand written", encoding="utf-8")
    scaffold_agent(tx(project), "extractor")
    assert soul.read_text(encoding="utf-8") == "hand written"
