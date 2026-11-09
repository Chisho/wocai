"""Mode off (`defaults.sandbox: false` in `app.json`): Copilot runs with
`--no-sandbox`, the folders of `--add-dir` and the deny rules of
`--deny-tool write(...)` (sandbox design §9, SPEC §5). Temporary, for tests
only: TASK-094 deletes this module, `Open`, the `match` in `copilot_args`
and the `isinstance` in `run_with_grant`.

`--allow-all-tools` lets Copilot do what the user can (design U7): mode off
gives no isolation.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from wocai.runtime.scripts import venv_env
from wocai.store.paths import CANVAS_FILE, resolve_in_project
from wocai.store.runstate import RUNTIME_OWNED
from wocai.store.transcript import ASSISTANT_DIR, ASSISTANT_LOG, TRANSCRIPT_JSONL, TRANSCRIPT_MD


@dataclass(frozen=True)
class Open:
    """The folders and the deny rules of one attempt or turn in mode off."""

    add_dirs: list[Path] = field(default_factory=list)
    deny_writes: list[str] = field(default_factory=list)


def open_env(extra: dict[str, str], venv_scripts: Path) -> dict[str, str]:
    """The environment of Copilot in mode off: the environment of the app,
    with `extra` added and the venv of Wocai (`venv_env`: PATH,
    VIRTUAL_ENV, UTF-8, no .pyc files, no package index for pip), so the
    shell of Copilot uses the venv's `python` and `wocai`. The tokens of the
    app stay: Copilot needs them to sign in."""
    return venv_env({**os.environ, **extra}, venv_scripts)


# -- a stage -----------------------------------------------------------------


def reach_folders(root: Path, own: list[str], reach: list[str]) -> list[str]:
    """The folder of each input and upstream output that is not one of the
    stage's `own` folders and not in one, each one time, in order. Each
    folder is compared as it resolves; a folder that leaves the project
    fails closed (PathError)."""
    own_resolved = [resolve_in_project(root, folder) for folder in own]
    folders: list[str] = []
    for path in reach:
        parent = PurePosixPath(path).parent.as_posix()
        resolved = resolve_in_project(root, parent)
        if any(resolved == folder or folder in resolved.parents for folder in own_resolved):
            continue
        if parent not in folders:
            folders.append(parent)
    return folders


def stage_add_dirs(root: Path, own: list[str], reach_folders: list[str]) -> list[Path]:
    """The folders Copilot may use: `own` (the workspace, the run folder
    and, when it exists, the stage's scripts folder), then the reach
    folders, as each one resolves: a path that leaves the project fails
    closed. Copilot cannot tell read from write per --add-dir folder (U7):
    the deny rules make a reach folder read-only (`stage_deny_writes`)."""
    return [resolve_in_project(root, folder) for folder in [*own, *reach_folders]]


def stage_deny_writes(
    root: Path, agent: str, run_rel: str, scripts: str | None, reach_folders: list[str]
) -> list[str]:
    """The paths that Copilot may not write, absolute as they resolve: the
    files of the project store (canvas.json, history), the agent's settings,
    the stage's attached scripts, the records of the run (run.json,
    run-report.md, run.log: the runtime writes them), and each reach folder
    (the folders of the inputs and of the upstream outputs, which the agent
    only reads: copilot-local design §8.3)."""
    names = [
        CANVAS_FILE,
        "history",
        f"agents/{agent}/agent.json",
        *([scripts] if scripts else []),
        *(f"{run_rel}/{name}" for name in sorted(RUNTIME_OWNED)),
        *reach_folders,
    ]
    return [str(resolve_in_project(root, name)) for name in names]


def stage_open(root: Path, agent: str, run_rel: str, own: list[str], scripts: str | None, reach: list[str]) -> Open:
    """The `Open` of one stage attempt."""
    folders = reach_folders(root, own, reach)
    return Open(
        add_dirs=stage_add_dirs(root, own, folders),
        deny_writes=stage_deny_writes(root, agent, run_rel, scripts, folders),
    )


# -- a turn ------------------------------------------------------------------


def turn_deny_writes(root: Path) -> list[str]:
    """The paths that Copilot may not write, absolute as they resolve: the
    files of the project store (canvas.json, history, the transcript and the
    log of the Assistant), each agent's settings and each agent's run
    records. assistant/turns/ stays writable: Copilot writes its session
    there (`--share`). If Copilot does not keep to a rule, an edit of
    canvas.json or an agent.json is on the watcher's surface: it is recorded
    as part of the turn, and "Undo this turn" removes it (copilot-local
    design §8.3). The watcher does not record an edit under history/,
    assistant/ or runs/; the rules and the instructions are the only guard
    there."""
    base = root.resolve()
    owned = [
        CANVAS_FILE,
        "history",
        f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}",
        f"{ASSISTANT_DIR}/{TRANSCRIPT_MD}",
        f"{ASSISTANT_DIR}/{ASSISTANT_LOG}",
    ]
    return [
        *(str(resolve_in_project(root, name)) for name in owned),
        str(base / "agents" / "*" / "agent.json"),
        str(base / "agents" / "*" / "runs"),
    ]


def turn_open(root: Path) -> Open:
    """The `Open` of one turn: the project folder and the deny rules."""
    return Open(add_dirs=[root.resolve()], deny_writes=turn_deny_writes(root))
