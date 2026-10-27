"""Helpers for the tests that run the fake Copilot (copilot-local design §12)."""

from __future__ import annotations

import json
from pathlib import Path

import wocai

REPO = Path(wocai.__file__).parents[2]
VENV_SCRIPTS = REPO / ".venv" / "Scripts"


def fake_command() -> tuple[str, ...]:
    """The command that starts the fake Copilot: the venv's Python and the
    fake's script."""
    return (str(VENV_SCRIPTS / "python.exe"), str(Path(__file__).with_name("fake_copilot.py")))


def write_script(tmp_path: Path, actions: list[dict]) -> Path:
    """Write the actions the fake does. Give the path to the fake in the
    FAKE_COPILOT_SCRIPT variable."""
    path = tmp_path / "fake-copilot-script.json"
    path.write_text(json.dumps(actions), encoding="utf-8")
    return path
