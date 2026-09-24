"""A run folder made the way the runtime makes one — through the store, as
the run itself — for tests that need finished (or failed) runs on disk
without driving the agent loop."""

from __future__ import annotations

import itertools

from wocai.store.commands import Author, CreateRunFolder, WriteFile, WriteRunState
from wocai.store.runstate import RunState, StageState, run_dir
from wocai.store.store import ProjectStore

RUNNER = Author(kind="agent_run", id="r1")
_CLOCK = itertools.count(1)
"""Each run is created after the one before it, as on a real clock."""


async def make_run(
    store: ProjectStore,
    run_id: str,
    files: dict[str, str],
    *,
    status: str = "finished",
    agent: str = "extractor",
    project: str = "demo",
    declared: tuple[str, ...] = (),
) -> None:
    """`files` are run-relative; `declared` (run-relative too) are the files
    the single stage names in its finish_stage."""
    author = Author(kind="agent_run", id=run_id)
    await store.apply(CreateRunFolder(project=project, agent=agent, run_id=run_id), author)
    folder = run_dir(agent, run_id)
    for name, text in files.items():
        await store.apply(WriteFile(project=project, path=f"{folder}/{name}", text=text), author)
    state = RunState(
        run_id=run_id,
        project=project,
        agent=agent,
        status=status,
        created_at=f"2026-09-01T{next(_CLOCK):08d}Z",
        finished_at="2026-09-01T01:00:00Z",
        stages=[
            StageState(
                folder="10-work",
                status="finished" if status == "finished" else "failed",
                outputs=[f"{folder}/{name}" for name in declared],
            )
        ],
    )
    await store.apply(
        WriteRunState(project=project, agent=agent, run_id=run_id, state=state), author
    )
