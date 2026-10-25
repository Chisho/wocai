"""The pure planner of a stage run (Pass 8, design §2).

It chooses the source run, builds the refusals and the warnings, and checks
the copy against the limits. It does no I/O and reads no clock: the run
manager gives it the runs as read and the sizes that the store measured.

The rule (C7): the source of a stage run of stage N is one run, the workflow
run of the agent that holds every stage before N and has the greatest finish
time of the last of them. One run keeps the inputs consistent: each stage's
results were made from the stages before it in that run. A missing
prerequisite is refused and named (rules.md); it is never made up.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import PurePosixPath
from typing import NamedTuple

from pydantic import BaseModel

from wocai.store import transfer_format
from wocai.store.paths import is_usable_relpath, printable_cut
from wocai.store.runstate import (
    RUNTIME_OWNED,
    WORKFLOW_KINDS,
    CopiedStage,
    RunState,
    holds,
    made_at,
    results_of,
    run_dir,
    stage_order,
)
from wocai.store.sizes import size_text

STAGE_COPY_FILE_MAX_BYTES = transfer_format.PROJECT_IMPORT_FILE_MAX_BYTES
STAGE_COPY_TOTAL_MAX_BYTES = transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES
"""The copy limits: the export limits, 256 MiB a file and 1 GiB in all (C9)."""

_RENAMED = " A stage that was renamed or moved counts as a new stage."


class Refusal(BaseModel):
    code: str
    message: str


class PlannedStage(BaseModel):
    folder: str
    made_in: str
    finished_at: str
    files: int


class StageRunPlan(BaseModel):
    """What a stage run would use, or why it cannot start (the plan route)."""

    stage: str
    position: int
    total: int
    source: str | None
    stages: list[PlannedStage]
    files: int
    bytes: int
    warnings: list[str]
    refusal: Refusal | None


class SourceChoice(NamedTuple):
    source: RunState | None
    """None for the first stage."""
    copied: list[CopiedStage]
    """One entry for each needed stage. The paths are the paths of the new run.
    `made_in` and `finished_at` name the run where the stage really ran, also
    through a chain."""
    sources: list[str]
    """The paths to copy, in the source run folder, each one time."""
    warnings: list[str]


def needed_text(folders: Sequence[str]) -> str:
    """`a`; `a and b`; `a to z` (P12)."""
    if len(folders) == 1:
        return folders[0]
    if len(folders) == 2:
        return f"{folders[0]} and {folders[1]}"
    return f"{folders[0]} to {folders[-1]}"


def choose_source(
    *, agent: str, stage: str, workflow: list[str], runs: list[RunState], run_id: str
) -> SourceChoice | Refusal:
    """The source of a stage run of `stage` that gets the id `run_id`, what to
    copy from it and the warnings; or the refusal that names what must run
    first. `runs` are the runs of the agent as read; a live run holds nothing."""
    if stage not in workflow:
        return Refusal(code="not_found", message=f"Agent '{agent}' has no stage '{stage}'")
    needed = workflow[: workflow.index(stage)]
    if not needed:
        return SourceChoice(source=None, copied=[], sources=[], warnings=[])
    others = [r for r in runs if r.agent == agent and r.run_id != run_id]
    source = _newest_holder(others, needed)
    if source is None:
        return _refusal(stage, needed, others)

    warnings: list[str] = []
    copied: list[CopiedStage] = []
    sources: dict[str, None] = {}
    prefix = PurePosixPath(run_dir(agent, source.run_id)).parts
    target = run_dir(agent, run_id)
    for index, folder in enumerate(needed):
        newer = _newer_warning(others, source, needed, index)
        if newer is not None:
            warnings.append(newer)
        declared = results_of(source, folder) or []
        if not declared:
            warnings.append(
                f"Stage {folder} declared no result in run {source.run_id}, so nothing of it "
                f"was copied. If this stage needs a file of it, run stage {folder} again and "
                "declare the file in finish_stage."
            )
        outputs: dict[str, None] = {}
        for path in declared:
            # A declared path is kept as the model wrote it ("./", "//"), and
            # a run.json can be edited by hand ("..", another folder). Read it
            # by its parts, so that the record check and the run folder check
            # cannot be gone around, and one file is one source.
            said = f"Run {source.run_id} declared {printable_cut(path)} for stage {folder}."
            if not is_usable_relpath(path):
                warnings.append(f"{said} The app cannot use this path, so it was not copied.")
                continue
            parts = PurePosixPath(path).parts
            rest = parts[len(prefix):]
            if parts[: len(prefix)] != prefix or not rest:
                warnings.append(
                    f"{said} It is not a file in the folder of that run, so it was not copied."
                )
                continue
            if len(rest) == 1 and rest[0].casefold() in RUNTIME_OWNED:
                warnings.append(f"{said} It is a record of that run, so it was not copied.")
                continue
            outputs["/".join((target, *rest))] = None
            sources["/".join(parts)] = None
        made_in, finished_at = _made_where(source, folder)
        copied.append(
            CopiedStage(
                folder=folder, made_in=made_in, finished_at=finished_at, outputs=list(outputs)
            )
        )
    return SourceChoice(source=source, copied=copied, sources=list(sources), warnings=warnings)


def check_files(
    choice: SourceChoice,
    sizes: Mapping[str, int | None],
    *,
    source_id: str,
    owner: Callable[[str], str],
) -> tuple[int, int] | Refusal:
    """`(files, bytes)` of the copy, or the refusal. `sizes` gives the size of
    each source path when it is a regular file, else None; `owner` gives the
    stage that declared a path."""
    total = 0
    for path in choice.sources:
        size = sizes.get(path)
        if size is None:
            stage = owner(path)
            return Refusal(
                code="upstream_not_produced",
                message=(
                    f"Run {source_id} declared {path} for stage {stage}, but the file is gone "
                    f"or is not a regular file. Run stage {stage} again, or delete run "
                    f"{source_id}."
                ),
            )
        if size > STAGE_COPY_FILE_MAX_BYTES:
            return Refusal(
                code="copy_too_large",
                message=(
                    f"{path} is {size_text(size)}, more than 256 MiB, the limit for one copied "
                    "file. Run the agent instead."
                ),
            )
        total += size
    if total > STAGE_COPY_TOTAL_MAX_BYTES:
        return Refusal(
            code="copy_too_large",
            message=(
                f"The results to copy are {size_text(total)}, more than 1 GiB. Run the agent "
                "instead."
            ),
        )
    return len(choice.sources), total


def plan_view(
    stage: str,
    position: int,
    total: int,
    choice_or_refusal: SourceChoice | Refusal,
    totals: tuple[int, int] | Refusal | None,
) -> StageRunPlan:
    """The plan as the API gives it. `totals` is what `check_files` returned,
    or None when `choose_source` refused. A source choice with no totals is
    a fault of the caller (ValueError)."""
    if isinstance(choice_or_refusal, Refusal):
        return StageRunPlan(
            stage=stage, position=position, total=total, source=None, stages=[], files=0,
            bytes=0, warnings=[], refusal=choice_or_refusal,
        )
    if totals is None:
        raise ValueError("plan_view needs the totals of check_files for a source choice")
    choice = choice_or_refusal
    files, size = totals if isinstance(totals, tuple) else (0, 0)
    return StageRunPlan(
        stage=stage,
        position=position,
        total=total,
        source=choice.source.run_id if choice.source is not None else None,
        stages=[
            PlannedStage(
                folder=c.folder, made_in=c.made_in, finished_at=c.finished_at, files=len(c.outputs)
            )
            for c in choice.copied
        ],
        files=files,
        bytes=size,
        warnings=list(choice.warnings),
        refusal=totals if isinstance(totals, Refusal) else None,
    )


def _rank(state: RunState, folder: str) -> tuple[str, str, str]:
    """The order of the source rule: the finish time of `folder`, then the
    newest `(created_at, run_id)`."""
    return made_at(state, folder) or "", state.created_at, state.run_id


def _newest_holder(runs: list[RunState], folders: Sequence[str]) -> RunState | None:
    holders = [r for r in runs if all(holds(r, folder) for folder in folders)]
    if not holders:
        return None
    return max(holders, key=lambda r: _rank(r, folders[-1]))


def _refusal(stage: str, needed: list[str], runs: list[RunState]) -> Refusal:
    """R-none or R-part: the longest first part of the needed stages that one
    run holds, and the stage after it, which must run first."""
    held = 0
    holder: RunState | None = None
    for count in range(len(needed) - 1, 0, -1):
        holder = _newest_holder(runs, needed[:count])
        if holder is not None:
            held = count
            break
    if holder is None:
        first = needed[0]
        message = (
            f"Stage {stage} needs the results of {needed_text(needed)}. No run has finished "
            f"{first}. Run the agent, or run stage {first} first."
        )
        missing = first
    else:
        missing = needed[held]
        message = (
            f"Stage {stage} needs the results of {needed_text(needed)}. No run has finished all "
            f"of them. Run stage {missing} first (it uses run {holder.run_id} for "
            f"{needed_text(needed[:held])}), or run the agent."
        )
    if _renamed(missing, runs):
        message += _RENAMED
    return Refusal(code="upstream_not_produced", message=message)


def _renamed(folder: str, runs: list[RunState]) -> bool:
    """True when the agent has workflow runs and none of them had a stage, of
    its own or copied, of this folder name (P15). An agent that never ran has
    renamed nothing."""
    workflow_runs = [r for r in runs if r.kind in WORKFLOW_KINDS]
    return bool(workflow_runs) and all(folder not in stage_order(r) for r in workflow_runs)


def _newer_warning(
    runs: list[RunState], source: RunState, needed: list[str], index: int
) -> str | None:
    """W-newer for the needed stage at `index`: the newest other run that has
    newer results of it, which this stage run does not use."""
    folder = needed[index]
    used = made_at(source, folder) or ""
    newer = [
        r for r in runs
        if r.run_id != source.run_id and holds(r, folder) and (made_at(r, folder) or "") > used
    ]
    if not newer:
        return None
    other = max(newer, key=lambda r: _rank(r, folder))
    head = (
        f"Run {other.run_id} has newer results of {folder} (finished {made_at(other, folder)}). "
        "This stage run does not use them: "
    )
    last = needed[-1]
    if folder == last:
        # It holds the last needed stage newer than the source, so it does
        # not hold an earlier one (a stage added or renamed since it ran).
        return head + (
            f"run {other.run_id} does not have the results of all the stages before {folder}."
        )
    if all(holds(other, needed_folder) for needed_folder in needed):
        # It holds every needed stage, but the source won on the last one
        # (for example a resumed old run), ruling R6.
        return head + (
            f"the {last} of run {other.run_id} finished before the {last} of run "
            f"{source.run_id}."
        )
    head += f"no run has the stages after them, up to {last}. "
    following = needed[index + 1]
    if following == last:
        return head + f"To use them, run stage {following} first, then this stage."
    return head + (
        f"To use them, run the stages {following} to {last} one at a time first, then this stage."
    )


def _made_where(source: RunState, folder: str) -> tuple[str, str]:
    """The run where the stage really ran, and when it finished there. A
    stage that the source copied keeps the values of its copy (a chain)."""
    record = source.stage_run
    if record is not None:
        for copied in record.copied:
            if copied.folder == folder:
                return copied.made_in, copied.finished_at
    return source.run_id, made_at(source, folder) or ""
