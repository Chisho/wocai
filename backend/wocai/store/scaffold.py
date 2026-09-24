from __future__ import annotations

import json
from pathlib import Path

from wocai.store.canvas import Canvas, write_canvas
from wocai.store.layout import WORKFLOW_DIR, parse_stage_folder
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

The conditions that let this stage call finish_stage.
"""

AGENT_JSON_STUB = {
    "model": None,
    "budgets": {"stage_token_budget": None, "max_iterations": None},
    "outputs": [],
}


def scaffold_project(project_root: Path) -> None:
    """Project-level, before a Tx exists: plain Path writes. history/ is
    created here and stays empty until the first entry."""
    (project_root / "files").mkdir(parents=True, exist_ok=True)
    (project_root / "agents").mkdir(parents=True, exist_ok=True)
    (project_root / "history").mkdir(parents=True, exist_ok=True)
    if not (project_root / "canvas.json").exists():
        write_canvas(project_root, Canvas())


def scaffold_agent(tx: Tx, agent: str) -> None:
    for sub in (WORKFLOW_DIR, "workspace", "runs"):
        tx.mkdir(f"agents/{agent}/{sub}")
    _write_if_absent(tx, f"agents/{agent}/soul.md", SOUL_STUB.format(name=agent))
    _write_if_absent(
        tx, f"agents/{agent}/agent.json", json.dumps(AGENT_JSON_STUB, indent=2) + "\n"
    )


def scaffold_stage(tx: Tx, agent: str, folder: str, title: str) -> None:
    number, _ = parse_stage_folder(folder)
    stage = f"agents/{agent}/{WORKFLOW_DIR}/{folder}"
    tx.mkdir(f"{stage}/scripts")
    _write_if_absent(tx, f"{stage}/rules.md", RULES_STUB.format(number=number, title=title))


def _write_if_absent(tx: Tx, relpath: str, content: str) -> None:
    """Scaffolding never clobbers work a human already did. LF is pinned by
    Tx.write_text for the reason stated on that method."""
    if not (tx.root / relpath).exists():
        tx.write_text(relpath, content)
