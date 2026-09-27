from __future__ import annotations

import json
from pathlib import Path

from wocai.store import confined
from wocai.store.canvas import Canvas, write_canvas
from wocai.store.layout import DEFAULT_REQUIREMENTS, ENV_DIR, ENV_IN, WORKFLOW_DIR, parse_stage_folder
from wocai.store.tx import Tx

SOUL_STUB = """# {name}

## Who this agent is

Describe the agent's identity and the job it exists to do.

## Style

How it works and how it communicates.

## Standing constraints

Rules that apply in every stage, without exception.
"""

RULES_STUB = """# Stage {number} — {title}

## Goal

What this stage must accomplish.

## Rules

1. Replace this with the stage's actual rules.

## Done when

{done_when}
"""

DONE_WHEN_TEMPLATE = """\
The run folder holds this stage's output file, named in finish_stage. The
agent's output template declares {names}: name here the ones this stage
writes, with exactly those file names."""

DONE_WHEN_NO_TEMPLATE = """\
The run folder holds this stage's output file, named in finish_stage. The
agent's output template declares no file yet: name the file here, and
declare it in the template with the same name."""

AGENT_JSON_STUB = {
    "model": None,
    "budgets": {"stage_token_budget": None, "max_iterations": None},
    "outputs": [],
}


def scaffold_project(project_root: Path) -> None:
    """Project-level, before a Tx exists. The project folder itself sits in
    the projects root the app owns; everything inside it is made through
    `confined`. history/ is created here and stays empty until the first
    entry. environment/ gets the default requirements.in (Phase 8C); an
    existing one is kept."""
    project_root.mkdir(parents=True, exist_ok=True)
    for folder in ("files", "agents", "history", ENV_DIR):
        confined.ensure_folder(project_root, folder)
    if not confined.exists(project_root, "canvas.json"):
        write_canvas(project_root, Canvas())
    if not confined.exists(project_root, ENV_IN):
        confined.write_text(project_root, ENV_IN, DEFAULT_REQUIREMENTS)


def scaffold_agent(tx: Tx, agent: str) -> None:
    for sub in (WORKFLOW_DIR, "workspace", "runs"):
        tx.mkdir(f"agents/{agent}/{sub}")
    _write_if_absent(tx, f"agents/{agent}/soul.md", SOUL_STUB.format(name=agent))
    _write_if_absent(
        tx, f"agents/{agent}/agent.json", json.dumps(AGENT_JSON_STUB, indent=2) + "\n"
    )


def scaffold_stage(
    tx: Tx, agent: str, folder: str, title: str, deliverables: list[str]
) -> None:
    """`deliverables` are the output template's file names. The stub's "Done
    when" names them, so the rules and the template start out naming the
    same files (BUG-033: a "Done when" naming index.md against a template
    naming 10-index.md cost a live run an amendment and a retry)."""
    number, _ = parse_stage_folder(folder)
    stage = f"agents/{agent}/{WORKFLOW_DIR}/{folder}"
    tx.mkdir(f"{stage}/scripts")
    done_when = (
        DONE_WHEN_TEMPLATE.format(names=", ".join(f"`{name}`" for name in deliverables))
        if deliverables
        else DONE_WHEN_NO_TEMPLATE
    )
    _write_if_absent(
        tx,
        f"{stage}/rules.md",
        RULES_STUB.format(number=number, title=title, done_when=done_when),
    )


def _write_if_absent(tx: Tx, relpath: str, content: str) -> None:
    """Scaffolding never clobbers work a human already did. LF is pinned by
    Tx.write_text for the reason stated on that method."""
    if not confined.exists(tx.root, relpath):
        tx.write_text(relpath, content)
