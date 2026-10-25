"""Output resolution and staleness (Pass 8, design §5 and §7).

Pure functions over the run index of one agent: `get_project` calls them
each time the canvas is read. Nothing they give is stored (state is files:
the run records are the facts, and these are derived from them). The store
never imports the runtime (P6), so they live in the store package.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import PurePosixPath

from pydantic import BaseModel

from wocai.store.runstate import RunState, made_at, made_files, maker_of, run_dir, stage_order


class StaleNote(BaseModel):
    """Why an Output is stale: stage run `stage_run` (T) made new results of
    `stage` (N) at `since`, after run `run` (R) made the Output's file in
    stage `made_by` (M) from the results of N of `based_on`."""

    stage_run: str
    stage: str
    made_by: str
    run: str
    since: str
    based_on: str
    """`made_at(R, N)` (P7): the version of N that the file was made from."""


def _newest(runs: Mapping[str, RunState], run_ids: list[str]) -> str | None:
    """The run id with the greatest `(created_at, run_id)` (C11)."""
    if not run_ids:
        return None
    return max(run_ids, key=lambda run_id: (runs[run_id].created_at, run_id))


def _made(state: RunState, slug: str, run_id: str, name: str) -> bool:
    """True when the run's own stages declared the file `name` (C19). A
    declared path is kept as the model wrote it, so it is compared in its
    plain form ("./a" is "a")."""
    target = PurePosixPath(f"{run_dir(slug, run_id)}/{name}")
    return any(PurePosixPath(path) == target for path in made_files(state))


def output_run(runs: Mapping[str, RunState], slug: str, name: str) -> str | None:
    """The run whose file the Output `name` shows (design §5): the newest
    `finished` run of the agent that is an agent run, or a stage run whose
    own stage made the file. A copy is not made by the stage run that holds
    it; a script run and a run that did not finish are never the answer.
    None when no run is a candidate."""
    candidates = [
        run_id
        for run_id, state in runs.items()
        if state.status == "finished"
        and (
            state.kind == "agent"
            or (state.kind == "stage" and _made(state, slug, run_id, name))
        )
    ]
    return _newest(runs, candidates)


def stale_note(
    runs: Mapping[str, RunState], slug: str, run_id: str, name: str
) -> StaleNote | None:
    """The note of the Output `name` that resolves to run `run_id` (R), or
    None when it is not stale (design §7, D9).

    It is stale when a `finished` stage run T (not R) ran a stage N that is
    before M (the stage that made the file in R) in R's own stage order,
    and T finished N after N finished for R. The note names the newest such
    T. A stage that is not in R's order (renamed or moved) is no N. Only a
    stage run counts: a full run that made N again and failed later moved
    no Output, and a newer finished full run is R itself."""
    state = runs.get(run_id)
    if state is None:
        return None
    maker = maker_of(state, f"{run_dir(slug, run_id)}/{name}")
    order = stage_order(state)
    if maker is None or maker not in order:
        return None
    earlier = set(order[: order.index(maker)])
    found: dict[str, tuple[str, str, str]] = {}
    for other_id, other in runs.items():
        if other_id == run_id or other.kind != "stage" or other.status != "finished":
            continue
        assert other.stage_run is not None  # the RunState validator
        stage = other.stage_run.stage
        if stage not in earlier:
            continue
        since, based_on = made_at(other, stage), made_at(state, stage)
        if since is None or based_on is None or since <= based_on:
            continue
        found[other_id] = (stage, since, based_on)
    newest = _newest(runs, list(found))
    if newest is None:
        return None
    stage, since, based_on = found[newest]
    return StaleNote(
        stage_run=newest, stage=stage, made_by=maker, run=run_id, since=since, based_on=based_on
    )


def stale_sentence(note: StaleNote) -> str:
    """The sentence that the stale badge, the Output's pane and the warning
    of a downstream run give (Global Constraints, exact). It says "this
    file", so it needs no file name."""
    return (
        f"Stale. Run {note.run} made this file in stage {note.made_by} from the results of "
        f"{note.stage} of {note.based_on}. Stage run {note.stage_run} made new results of "
        f"{note.stage} on {note.since}. To make this file again, run stage {note.made_by} "
        "alone, or run the agent."
    )
