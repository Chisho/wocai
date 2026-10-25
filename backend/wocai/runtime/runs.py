from __future__ import annotations

import asyncio
import logging
import shlex
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from wocai.models.types import ModelError, Usage
from wocai.runtime.context import Deliverable, Manifest, PreviousAttempt, build_stage_context
from wocai.runtime.compaction import CompactionSettings, compaction_trigger
from wocai.runtime.loop import LoopEvent, LoopOutcome, run_loop
from wocai.runtime.masking import MaskingSettings, trigger_tokens
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.report import (
    log_line,
    report_header,
    script_header,
    script_section,
    stage_run_header,
    stage_section,
    stream_lines,
    summary_lines,
)
from wocai.runtime.scope import AgentScope
from wocai.runtime.stage_run import (
    Refusal,
    SourceChoice,
    StageRunPlan,
    check_files,
    choose_source,
    no_stage,
    plan_view,
)
from wocai.runtime.tools import (
    CLEARABLE,
    AgentToolset,
    ScriptStreams,
    refuse_oversized_arguments,
    refuse_secret_arguments,
)
from wocai.runtime.wiring import Wiring, resolve_wiring
from wocai.runtime.worker_client import WorkerClient, WorkerRefused, WorkerUnavailable
from wocai.store.commands import (
    AppendFile,
    Author,
    CopyRunFiles,
    CreateRunFolder,
    WriteFile,
    WriteRunState,
)
from wocai.store.config import ConfigStore
from wocai.store.outputs import stale_sentence
from wocai.store.paths import PathError, resolve_in_project, validate_segment
from wocai.store.runstate import (
    RUN_LOG_FILE,
    RUN_REPORT_FILE,
    WORKFLOW_KINDS,
    Budget,
    CopiedStage,
    MaskRecord,
    RunKind,
    RunState,
    ScriptRecord,
    StageCompaction,
    StageRunRecord,
    StageState,
    run_dir,
    source_path,
    stage_position,
)
from wocai.store.sizes import files_text, size_text
from wocai.store.store import FolderNames, FolderWalk, ProjectStore
from wocai.worker.schema import ScriptLimits

log = logging.getLogger(__name__)

RESUMABLE = {"failed", "interrupted", "cancelled"}

SCRIPT_MADE_CAP = 200
"""The files a script run names as made in its run.json and its report. A
script can extract a million files; the record names the first ones and
says there are more."""

RUN_FILES_CAP = 50
"""Entries of the run folder named in a stage's context. A run folder can hold
hundreds of extracted files; the context names the first ones, breadth
first, and says the list was cut (BUG-033)."""

_ENDED_BY: dict[str, str] = {
    "finished": "finish_stage",
    "failed": "fail_stage",
    "budget_exhausted": "budget",
    "iterations_exhausted": "iterations",
    "model_error": "model_error",
}


def _runtime_author(run_id: str) -> Author:
    """Who a run's writes belong to (SPEC §7, and this plan's own constraint).

    Not the user who pressed Run. Phase 4 decides undoability from this field:
    a file an agent produced is a record of something that happened, and
    `agent_run` is what marks it as one.
    """
    return Author(kind="agent_run", id=run_id)


def _now() -> str:
    """UTC, always. A project folder travels between machines (SPEC §3); a run
    report in local time lies about itself after the trip."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _clearings(stage: StageState) -> list[MaskRecord]:
    """The clearings of the stage's latest attempt: the ones its section
    lists (Phase 8D)."""
    return [record for record in stage.masking if record.attempt == stage.attempts]


def _compactions(stage: StageState) -> list[StageCompaction]:
    """The compactions of the stage's latest attempt: the ones its section
    lists (Pass 7)."""
    return [record for record in stage.compactions if record.attempt == stage.attempts]


def _stream_block(streams: ScriptStreams) -> str:
    """The continuation lines of one script's streams in run.log (Phase 9,
    R4): stdout first, then stderr. The streams are redacted already."""
    return stream_lines("stdout", streams.stdout, streams.stdout_truncated) + stream_lines(
        "stderr", streams.stderr, streams.stderr_truncated
    )


def _sentence(text: str) -> str:
    return text if text.endswith(".") else f"{text}."


def _upstream_warnings(wiring: Wiring) -> list[str]:
    """W-upstream: one line for each stale upstream Output wired into the
    run (C12). The run starts, and its report and its log say so."""
    return [
        f"Upstream Output {item.name} of agent {item.agent} is stale: {stale_sentence(item.note)}"
        for item in wiring.stale
    ]


def _copy_targets(copied: list[CopiedStage]) -> dict[str, str]:
    """Each path of the stage run folder that the copy writes, and the stage
    that declared it, in the order of the copy. A path declared by two
    stages is one path (the first stage keeps it)."""
    targets: dict[str, str] = {}
    for stage in copied:
        for path in stage.outputs:
            targets.setdefault(path, stage.folder)
    return targets


_PLAN_RUN_ID = ""
"""The run id that a plan with no claim gives the planner: no run has it. The
planner makes each path of the new run folder as `run_dir(agent, run_id)`,
"/" and the rest of the path, so `source_path` gives the right source from
it too; the plan shows only the counts of those paths."""


class _StageStart(NamedTuple):
    """What the checks of a stage run found (design §8, steps 1–6)."""

    run_id: str
    """The minted id with the claim; `_PLAN_RUN_ID` with no claim."""
    workflow: list[str]
    wiring: Wiring
    model_label: str
    choice: SourceChoice
    totals: tuple[int, int] | Refusal
    """`(files, bytes)` of the copy, or the refusal of the source files. The
    plan shows that refusal with the source; a start with the claim raises
    it."""


class RunManager:
    """Turns a graph into a run and drives it (SPEC §5).

    A run is a background asyncio task: `start` returns as soon as the run
    folder exists and the first state is written, so the UI renders "running"
    immediately rather than holding an HTTP request open for minutes.

    Three kinds of run: an agent run drives the agent's workflow; a stage
    run (Pass 8) drives one stage of it, from the results of the earlier
    stages copied in from an earlier run; a script run (Phase 8C) runs one
    script of the agent in the project's environment, with no model. The
    agent and stage runs are the workflow runs: at most one of them per
    agent at a time. A script run can run beside one. Every start checks
    the environment first.
    """

    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        models,
        executor: WorkerClient,
        environments: EnvironmentManager,
        emit=None,
    ) -> None:
        self._store = store
        self._config = config
        self._models = models
        self._executor = executor
        self._environments = environments
        self._emit = emit
        self._tasks: dict[str, asyncio.Task] = {}
        self._inner: dict[str, asyncio.Task] = {}
        # Every run this manager holds, by `project/agent/run-id`, with its
        # kind: from the moment its id is minted (or its resume spawns) to
        # the end of its task. Set with no await after the environment
        # check, so `busy` names a run from its first write on, before it
        # is in `_tasks`.
        self._kinds: dict[str, RunKind] = {}
        # Script runs whose `## Script` section is written: a cancel that
        # lands after it does not write a second one.
        self._script_sections: set[str] = set()
        # Workflow runs only, by `project/agent`: the one-workflow-run rule.
        # Reserved synchronously by `_preflight`, before any await. `_tasks` is
        # only populated at the end of `_spawn`, several awaits later, so
        # guarding on it alone leaves a window in which two starts both pass —
        # closed today only by `store.apply` happening not to suspend, which is
        # luck, not design.
        self._starting: set[str] = set()
        # Set by `stop()`: a cancellation seen after it is the backend
        # stopping, not the user cancelling (BUG-027).
        self._stopping = False

    # -- public -------------------------------------------------------

    def live_run_ids(self, project: str, agent: str | None = None) -> set[str]:
        """Run ids currently executing in this project, each qualified by its
        agent (`agent/run-id`).

        A bare run id is unique only WITHIN an agent — `_mint_run_id` dedupes
        against that agent's own runs, so two agents started in the same
        second can share one (BUG-028) — so the qualified form is what a
        caller comparing across agents (a disk edit's `during_runs`, this
        method's own agent-less callers) can tell apart without ambiguity.
        Optionally narrowed to one agent, in which case every returned id
        still carries that same agent, for one contract regardless of the
        filter.
        """
        prefix = f"{project}/{agent}/" if agent else f"{project}/"
        return {"/".join(key.split("/")[1:]) for key in self._tasks if key.startswith(prefix)}

    def held_run_keys(self) -> set[str]:
        """Every run this manager holds, in every project, as
        `project/agent/run-id`: from the moment its id is minted to the end
        of its task (Phase 9, R14). The project status reads a run in this
        set as live, so a run is `running` from its first `run.changed` on —
        `start` writes that frame before the task is in `_tasks`."""
        return set(self._kinds)

    def active_run_for(self, project: str, agent: str) -> str | None:
        """The live workflow run (agent or stage) of this agent. A script run
        is not one."""
        return self._live_of_kind(project, agent, WORKFLOW_KINDS)

    def live_script_run_for(self, project: str, agent: str) -> str | None:
        """A live script run of this agent (there can be more than one)."""
        return self._live_of_kind(project, agent, frozenset({"script"}))

    def _live_of_kind(
        self, project: str, agent: str, kinds: frozenset[str]
    ) -> str | None:
        prefix = f"{project}/{agent}/"
        return next(
            (
                key.split("/")[2]
                for key in self._tasks
                if key.startswith(prefix) and self._kinds.get(key) in kinds
            ),
            None,
        )

    def busy(self, project: str) -> str | None:
        """A run of any kind that is live or starting in this project, as
        `agent/run-id` (`… (starting)` before its task runs), or None. The
        environment's Sync and Update are refused while one is: the worker's
        /run does not check, and an Update removes the venv."""
        return self._held(project)

    def _held(self, project: str, agent: str | None = None) -> str | None:
        """The first run of any kind held in this project (or by this agent
        only), live or starting."""
        prefix = f"{project}/{agent}/" if agent is not None else f"{project}/"
        for key in self._tasks:
            if key.startswith(prefix):
                return key.split("/", 1)[1]
        for key in self._kinds:
            if key.startswith(prefix):
                return f"{key.split('/', 1)[1]} (starting)"
        for key in self._starting:
            if f"{key}/".startswith(prefix):
                return f"{key.split('/', 1)[1]} (starting)"
        return None

    def assert_no_live_run(self, project: str, agent: str | None = None) -> None:
        """Refuse a structural edit while a run holds these folder names.

        A run resolves stage folders at start and writes into
        `agents/<a>/runs/<id>/` for minutes. Renaming the agent, renumbering
        its stages or deleting the project mid-run leaves a run whose report
        names paths that no longer exist. Called by the structural routes and
        by the Assistant's canvas tools — one check, two callers.
        A run of either kind, live or starting, holds them.
        """
        live = self._held(project, agent)
        if live:
            raise PathError(
                "run_in_progress",
                f"Run {live} is in progress. Wait for it to finish or cancel it before "
                "renaming, reordering or deleting anything it is using.",
            )

    async def start(self, project: str, agent: str, requested_by: Author) -> RunState:
        """`requested_by` is the human who asked (the inert auth seam); every
        write the run then performs is authored by the run itself.

        The cheap refusals come first: a start they refuse starts no
        install. Then the environment check (it can install, which takes a
        while); from its return to the claim in `_preflight` there is no
        await, so a Sync cannot start in between."""
        self._preflight(project, agent, claim=False)
        self._require_stages(project, agent)
        await self._environments.ensure_ready(project)
        wiring, model_label = self._preflight(project, agent)
        run_id: str | None = None
        try:
            entry = self._config.entry(model_label)
            stages = self._require_stages(project, agent)
            run_id = self._mint_run_id(project, agent, "agent")
            redact = self._config.redactor()
            # Every write this run makes is authored by the RUN, not by the person
            # who pressed the button. SPEC §7 makes undoability follow the author:
            # files an agent produced are records of something that happened and
            # are not undoable, while a user's edits are. Recording them as `user`
            # would make Phase 4 offer to undo an agent's output.
            author = _runtime_author(run_id)

            state = RunState(
                run_id=run_id,
                project=project,
                agent=agent,
                kind="agent",
                status="running",
                created_at=_now(),
                model={"label": entry.label, "name": entry.model},
                inputs=list(wiring.inputs),
                upstream=list(wiring.upstream),
                stages=[StageState(folder=folder) for folder in stages],
            )
            await self._store.apply(
                CreateRunFolder(project=project, agent=agent, run_id=run_id), author
            )
            await self._append(
                project,
                agent,
                run_id,
                RUN_REPORT_FILE,
                report_header(
                    run_id=run_id,
                    agent=agent,
                    model=state.model,
                    created_at=state.created_at,
                    warnings=[redact(line) for line in _upstream_warnings(wiring)],
                ),
                author,
            )
            await self._persist(state, author)
        except BaseException:
            self._release(project, agent, "agent", run_id)
            raise
        self._spawn(state, author, lambda: self._drive(state, wiring, author, 0))
        return state

    def plan_stage(self, project: str, agent: str, stage: str) -> StageRunPlan:
        """What a stage run of `stage` would use, or why it cannot start: the
        checks of `start_stage` (design §8, steps 1–6) with no claim, no
        environment check and no write. A refusal of a check is in the plan
        (P8); only a missing project raises. The plan goes to the frontend,
        so its text is redacted, as `start_stage` redacts what it records."""
        self._store.project_root(project)
        redact = self._config.redactor()
        try:
            checked = self._check_stage_run(project, agent, stage, claim=False)
        except PathError as exc:
            position, total = self._stage_place(project, agent, stage)
            plan = plan_view(
                stage, position, total, Refusal(code=exc.code, message=exc.message), None
            )
        else:
            plan = plan_view(
                stage,
                checked.workflow.index(stage) + 1,
                len(checked.workflow),
                checked.choice,
                checked.totals,
            )
        return plan.model_copy(
            update={
                "stage": redact(plan.stage),
                "warnings": [redact(line) for line in plan.warnings],
                "refusal": (
                    Refusal(code=plan.refusal.code, message=redact(plan.refusal.message))
                    if plan.refusal is not None
                    else None
                ),
            }
        )

    async def start_stage(
        self, project: str, agent: str, stage: str, requested_by: Author
    ) -> RunState:
        """Run one stage of the agent's workflow alone (Pass 8), in a new run
        folder, from the results of the earlier stages of the newest run
        that holds them all. Returns when the run folder, its header and
        run.json exist; the copy and the stage run on in the run's task.

        The refusals come first and leave nothing (no folder, no claim).
        Then the environment check; from its return to the claim there is
        no await, as in `start`."""
        refusal = self.plan_stage(project, agent, stage).refusal
        if refusal is not None:
            raise PathError(refusal.code, refusal.message)
        await self._environments.ensure_ready(project)
        try:
            checked = self._check_stage_run(project, agent, stage, claim=True)
        except PathError as exc:
            # The state changed during the environment check. This refusal
            # goes to the caller too, so it is redacted as the plan's is.
            redact = self._config.redactor()
            detail = redact(exc.detail) if exc.detail is not None else None
            raise PathError(exc.code, redact(exc.message), detail) from None
        run_id = checked.run_id
        try:
            assert isinstance(checked.totals, tuple)  # with the claim, a refusal raises
            entry = self._config.entry(checked.model_label)
            author = _runtime_author(run_id)
            redact = self._config.redactor()
            choice = checked.choice
            record = StageRunRecord(
                stage=stage,
                position=checked.workflow.index(stage) + 1,
                total=len(checked.workflow),
                source=choice.source.run_id if choice.source is not None else None,
                copied=choice.copied,
                copy_done=choice.source is None,
                warnings=[redact(line) for line in choice.warnings],
            )
            state = RunState(
                run_id=run_id,
                project=project,
                agent=agent,
                kind="stage",
                status="running",
                created_at=_now(),
                model={"label": entry.label, "name": entry.model},
                inputs=list(checked.wiring.inputs),
                upstream=list(checked.wiring.upstream),
                stages=[StageState(folder=stage)],
                stage_run=record,
            )
            await self._store.apply(
                CreateRunFolder(project=project, agent=agent, run_id=run_id), author
            )
            await self._append(
                project, agent, run_id, RUN_REPORT_FILE,
                stage_run_header(
                    run_id=run_id,
                    agent=agent,
                    model=state.model,
                    created_at=state.created_at,
                    record=record,
                    sources={
                        target: source_path(agent, record.source, run_id, target)
                        for target in _copy_targets(record.copied)
                    }
                    if record.source is not None
                    else {},
                    sizes_total=checked.totals[1],
                    warnings=[redact(line) for line in _upstream_warnings(checked.wiring)],
                ),
                author,
            )
            await self._persist(state, author)
        except BaseException:
            self._release(project, agent, "stage", run_id)
            raise
        wiring = checked.wiring
        self._spawn(state, author, lambda: self._drive_stage(state, wiring, author))
        return state

    async def start_script(
        self, project: str, agent: str, path: str, args: list[str], requested_by: Author
    ) -> RunState:
        """Run one script of the agent in the project's environment, as a
        run of its own (Phase 8C). `path` is a `.py` file under
        `agents/<agent>/`; the script's cwd is the new run folder. Returns
        when the run folder and run.json exist; the script runs on."""
        # A key in the command line would reach run.json, every run view,
        # the report and the worker's argv, which any script can read.
        refuse_oversized_arguments(args)
        refuse_secret_arguments(self._config.contains_secret, path, args)
        self._script_file(project, agent, path)
        self._refuse_while_stopping()
        self._refuse_during_sync(project)
        await self._environments.ensure_ready(project)
        # No await from here to the claim: `busy` names this run before a
        # Sync can start. The script and the agent are looked up again: an
        # install can take minutes, and either can be deleted in that time.
        script = self._script_file(project, agent, path)
        self._refuse_while_stopping()
        self._refuse_during_sync(project)
        run_id = self._mint_run_id(project, agent, "script")
        try:
            author = _runtime_author(run_id)
            defaults = self._config.app_settings().defaults
            state = RunState(
                run_id=run_id,
                project=project,
                agent=agent,
                kind="script",
                status="running",
                created_at=_now(),
                script_limits=ScriptLimits(
                    timeout_s=defaults.script_timeout_s,
                    memory_cap_mb=defaults.script_memory_cap_mb,
                    output_cap_bytes=defaults.script_output_cap_bytes,
                ),
                script=ScriptRecord(path=path, args=list(args)),
            )
            await self._store.apply(
                CreateRunFolder(project=project, agent=agent, run_id=run_id), author
            )
            await self._append(
                project, agent, run_id, RUN_REPORT_FILE,
                script_header(run_id=run_id, agent=agent, path=path, created_at=state.created_at),
                author,
            )
            # run.json before the script starts: a run folder with none reads
            # as an agent run in the Not declared list.
            await self._persist(state, author)
        except BaseException:
            self._release(project, agent, "script", run_id)
            raise
        self._spawn(state, author, lambda: self._drive_script(state, script, author))
        return state

    async def resume(
        self, project: str, agent: str, run_id: str, requested_by: Author
    ) -> RunState:
        author = _runtime_author(run_id)
        # The cheap refusals first, so a refused resume starts no install;
        # then again after the environment check, with no await from there
        # to the claim in `_preflight`.
        self._resumable(project, agent, run_id)
        self._preflight(project, agent, claim=False)
        await self._environments.ensure_ready(project)
        state, index = self._resumable(project, agent, run_id)

        # Re-resolve wiring (CR-002 delta E): SPEC §6's repair flow explicitly
        # fixes a bad input or a bad connection and then re-runs from the
        # failed stage, which only works if the graph is read again here.
        wiring, model_label = self._preflight(project, agent)
        # Held from here, as a start holds its minted id: `_prepare_resume`
        # writes the `running` record and its `run.changed` before `_spawn`,
        # and the project status reads a run not in `_kinds` as interrupted.
        # Held as its own kind (P11): a stage run stays a stage run.
        kind = state.kind
        self._kinds[f"{project}/{agent}/{run_id}"] = kind
        try:
            state = await self._prepare_resume(
                state, project, agent, run_id, index, wiring, model_label, author
            )
        except BaseException:
            self._release(project, agent, kind, run_id)
            raise
        if state.stage_run is not None:
            self._spawn(state, author, lambda: self._drive_stage(state, wiring, author))
        else:
            self._spawn(state, author, lambda: self._drive(state, wiring, author, index))
        return state

    def _resumable(self, project: str, agent: str, run_id: str) -> tuple[RunState, int]:
        """The run as read now and the index of its first unfinished stage,
        or the refusal. Synchronous. A workflow run (agent or stage) can be
        resumed; a stage run whose copy did not end needs its source again
        (P16): the source run folder, and each file to copy as a regular
        file in it, checked here, before the claim."""
        self._refuse_while_stopping()
        if self.active_run_for(project, agent):
            raise PathError("run_in_progress", f"Agent {agent!r} already has a run in progress")
        state = self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))
        if state.kind == "script":
            raise PathError(
                "name_conflict", f"Run {run_id} is a script run. Start a new script run instead."
            )
        if state.status not in RESUMABLE:
            raise PathError(
                "name_conflict",
                f"Run {run_id} is {state.status} — only a failed, interrupted or "
                "cancelled run can be resumed.",
            )
        index = next(
            (
                i
                for i, stage in enumerate(state.stages)
                if stage.status not in ("finished", "skipped")
            ),
            None,
        )
        if index is None:
            raise PathError("name_conflict", f"Run {run_id} has no unfinished stage to resume")
        record = state.stage_run
        if record is not None and not record.copy_done:
            self._require_copy_source(project, agent, run_id, record)
        return state, index

    def _require_copy_source(
        self, project: str, agent: str, run_id: str, record: StageRunRecord
    ) -> None:
        """The source of a copy that is to be done again: R-resume-gone when
        its run folder is gone, else the refusal of its files. A record with
        a copy to do and no source is a run.json edited by hand (the start
        of a first stage has nothing to copy): refused, as the other runs
        that cannot be resumed are."""
        if record.source is None:
            raise PathError(
                "name_conflict",
                f"Run {run_id} is a stage run whose copy did not end, but its run.json names "
                "no source run. Start a new stage run.",
            )
        try:
            self._store.list_dir(project, run_dir(agent, record.source))
        except PathError:
            raise PathError(
                "not_found", f"Run {record.source} is gone. Start a new stage run."
            ) from None
        totals = self._check_sources(project, agent, run_id, record.source, record.copied)
        if isinstance(totals, Refusal):
            raise PathError(totals.code, totals.message)

    async def _prepare_resume(
        self, state: RunState, project: str, agent: str, run_id: str, index: int,
        wiring: Wiring, model_label: str, author: Author,
    ) -> RunState:
        """Everything a resume writes before its run spawns: the claim is
        held, and the caller releases it if this raises."""
        current = self._store.stage_folders(project, agent)
        if state.stages[index].folder not in current:
            raise PathError(
                "not_found",
                f"Stage {state.stages[index].folder!r} no longer exists — it was renamed "
                "or deleted since this run failed. Start a new run instead.",
            )
        entry = self._config.entry(model_label)
        # The read status and reason are needed below, after the copy resets
        # both — captured now, before that happens.
        was = state.status
        why = state.reason
        stage = state.stages[index]
        # The folder is the identity; the names inside run.json are a copy of
        # it (security I-3). A project copied whole (SPEC §3: portable) still
        # names the original in its run.json, and every later write goes
        # where `state` says — so the route's names win, and the log says
        # when they had to.
        recorded = (state.project, state.agent, state.run_id)
        state = state.model_copy(
            update={
                "project": project,
                "agent": agent,
                "run_id": run_id,
                "status": "running",
                "resumed_at": _now(),
                "reason": None,
                "inputs": list(wiring.inputs),
                "upstream": list(wiring.upstream),
                "model": {"label": entry.label, "name": entry.model},
            }
        )
        if recorded != (project, agent, run_id):
            await self._append(
                project, agent, run_id, RUN_LOG_FILE,
                log_line(
                    _now(),
                    "resume",
                    "record named {}/{}/{}; running as {}/{}/{}".format(*recorded, project, agent, run_id),
                ),
                author,
            )
        if was == "interrupted" and stage.attempts > 0:
            # The attempt a backend stop ended never got its section (BUG-010).
            # Written now, at resume, because resume is the first moment the
            # runtime legitimately writes in this run folder again; a run
            # that is never resumed keeps its derived status and no section
            # (CR-005 delta 6). The attempt's own figures and the stage totals
            # were both persisted live by _run_stage, so the closing line is
            # honest after a restart. A stage with no attempt gets none
            # (P18): the stop came before it started (between two stages, or
            # during the copy of a stage run), and no attempt is to report.
            await self._append(
                project, agent, run_id, RUN_REPORT_FILE,
                "\n" + stage_section(
                    stage_folder=stage.folder,
                    when=_today(),
                    status="interrupted",
                    attempt=stage.attempts,
                    report=(
                        "The backend stopped during this attempt after "
                        f"{stage.attempt_iterations} iterations."
                    ),
                    outputs=(),
                    attempt_iterations=stage.attempt_iterations,
                    attempt_usage=stage.attempt_usage,
                    total_iterations=stage.iterations,
                    total_usage=stage.usage,
                    usage_known=stage.usage_known,
                    cache_reported=stage.cache_reported,
                    attempt_cache_reported=stage.attempt_cache_reported,
                    clearings=_clearings(stage),
                    compactions=_compactions(stage),
                ),
                author,
            )
        await self._append(
            project, agent, run_id, RUN_LOG_FILE,
            log_line(
                _now(),
                "resume",
                f"{stage.folder} attempt {stage.attempts + 1} after {was}: "
                f"{why or 'no reason recorded'}",
            ),
            author,
        )
        await self._persist(state, author)
        return state

    async def cancel(self, project: str, agent: str, run_id: str) -> RunState:
        key = f"{project}/{agent}/{run_id}"
        inner = self._inner.get(key)
        if inner is None:
            raise PathError("not_found", f"Run {run_id} is not running")
        inner.cancel()
        task = self._tasks.get(key)
        if task is not None:
            await asyncio.wait([task])
        return self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))

    async def stop(self, timeout_s: float = 5.0) -> None:
        """The backend is stopping (BUG-027): cancel every live run and wait
        at most `timeout_s` in total for them to end.

        Each run appends a run.log line saying the backend stopped it, and
        records its scripts' workspace writes as its own (the reconcile every
        run ends with; skipping it would let the next startup scan record
        them as undoable disk edits). run.json and run-report.md are not
        written: a run left `running` with no live task reads back as
        `interrupted` (SPEC §5), derived on read, and resumes like a failed
        run, when its attempt gets its (INTERRUPTED) section.
        """
        self._stopping = True
        # Only the inner tasks: each supervisor writes the run.log line and
        # reconciles the workspace. One whose inner task does not exist yet
        # cancels it itself on creation.
        for inner in list(self._inner.values()):
            inner.cancel()
        if self._tasks:
            await asyncio.wait(list(self._tasks.values()), timeout=timeout_s)

    async def wait(self, project: str, agent: str, run_id: str, timeout_s: float) -> RunState:
        """Block until this run's task ends or `timeout_s` passes, then read it.

        For the Assistant's wait_for_run tool: "start the run and report what
        came out" is one iteration this way instead of a polling loop that
        spends tokens. A timeout returns the run as it stands — running — and
        never cancels it; `asyncio.wait` leaves the awaited task alone. If the
        caller is itself cancelled, the wait ends and the run keeps going.
        """
        task = self._tasks.get(f"{project}/{agent}/{run_id}")
        if task is not None:
            await asyncio.wait([task], timeout=timeout_s)
        return self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))

    # -- internals ----------------------------------------------------

    def _refuse_while_stopping(self) -> None:
        """No run starts once `stop()` has begun (W3): nothing would cancel
        it, and it would end `failed` when the model client closes under it
        — an Assistant turn still in flight can ask for one."""
        if self._stopping:
            raise PathError(
                "backend_stopping",
                "The backend is stopping, so no run can start now. Start it again "
                "once the backend is back.",
            )

    def _refuse_during_sync(self, project: str) -> None:
        """A user's Sync or Update holds the project: no run starts. After
        `ensure_ready` this is a second look with no await before the
        claim, so the two cannot disagree."""
        if self._environments.live_mode(project) in ("sync", "update"):
            raise PathError(
                "environment_not_ready",
                "A sync is running in this project. Start the run when it has ended.",
            )

    def _require_agent(self, project: str, agent: str) -> None:
        """`agent` is the exact name of an agent folder. On a case-blind
        mount `A` opens `agents/a/`, but a run held as `A` would not hold
        `a` for `assert_no_live_run`: the name must match as it is on disk."""
        validate_segment(agent)
        if f"agents/{agent}/" not in self._safe_list(project, "agents").paths:
            raise PathError("not_found", f"No agent named {agent!r}")

    def _require_stages(self, project: str, agent: str) -> list[str]:
        stages = self._store.stage_folders(project, agent)
        if not stages:
            raise PathError(
                "upstream_not_produced",
                f"Agent {agent!r} has no stages — add one before running it.",
            )
        return stages

    def _script_file(self, project: str, agent: str, path: str) -> Path:
        """The script of a script run: a `.py` file under `agents/<agent>/`,
        by where it resolves to, not only by how it is spelled — a link in
        the workspace to another agent's script is refused."""
        self._require_agent(project, agent)
        refusal = PathError(
            "invalid_name",
            f"{path} is not a script of agent {agent!r} (a .py file under agents/{agent}/).",
        )
        if not (path.startswith(f"agents/{agent}/") and path.endswith(".py")):
            raise refusal
        root = self._store.project_root(project)
        resolved = resolve_in_project(root, path)
        if resolve_in_project(root, f"agents/{agent}") not in resolved.parents:
            raise refusal
        if not self._store.file_exists(project, path):
            raise PathError("not_found", f"{path} is not a file in this project.")
        return resolved

    def _require_stage(self, project: str, agent: str, stage: str) -> list[str]:
        """The agent's current workflow, which must have the folder `stage`."""
        workflow = self._store.stage_folders(project, agent)
        if stage not in workflow:
            refusal = no_stage(agent, stage)
            raise PathError(refusal.code, refusal.message)
        return workflow

    def _stage_place(self, project: str, agent: str, stage: str) -> tuple[int, int]:
        """The position of `stage` and the stage count, for a refused plan;
        0 when it cannot be read or the stage is not there."""
        try:
            workflow = self._store.stage_folders(project, agent)
        except PathError:
            return 0, 0
        return (workflow.index(stage) + 1 if stage in workflow else 0), len(workflow)

    def _check_stage_run(
        self, project: str, agent: str, stage: str, *, claim: bool
    ) -> _StageStart:
        """The checks of a stage run (design §8, steps 1–6), synchronous:
        the start refusals, the stage, the model, the wiring, no live
        workflow run of the agent, then the source rule and the source
        files with the limits. A refusal raises, except a refusal of the
        source files with no claim: the plan shows it with its source.

        With `claim`, the agent is claimed and the run id minted before the
        source rule (no await in between). A refusal after that gives both
        back."""
        wiring, model_label = self._preflight(project, agent, claim=claim, stage=stage)
        run_id: str | None = None
        try:
            run_id = self._mint_run_id(project, agent, "stage") if claim else _PLAN_RUN_ID
            workflow = self._require_stage(project, agent, stage)
            choice = choose_source(
                agent=agent,
                stage=stage,
                workflow=workflow,
                runs=self._store.list_runs(project, agent, live=self.live_run_ids(project)),
                run_id=run_id,
            )
            if isinstance(choice, Refusal):
                raise PathError(choice.code, choice.message)
            totals = (
                self._check_sources(project, agent, run_id, choice.source.run_id, choice.copied)
                if choice.source is not None
                else (0, 0)
            )
            if claim and isinstance(totals, Refusal):
                raise PathError(totals.code, totals.message)
        except BaseException:
            if claim:
                self._release(project, agent, "stage", run_id)
            raise
        return _StageStart(run_id, workflow, wiring, model_label, choice, totals)

    def _check_sources(
        self, project: str, agent: str, run_id: str, source: str, copied: list[CopiedStage]
    ) -> tuple[int, int] | Refusal:
        """`check_files` of the files that a copy into the run `run_id` reads
        from the run `source`, as the store measures them now: each one a
        regular file in the source run folder, within the limits (R-gone,
        R-file, R-total). The copied paths are the planner's normalized
        paths, so the sources made from them are the planner's sources."""
        owners = {
            source_path(agent, source, run_id, target): stage
            for target, stage in _copy_targets(copied).items()
        }
        sources = list(owners)
        return check_files(
            SourceChoice(source=None, copied=copied, sources=sources, warnings=[]),
            self._store.regular_file_sizes(project, sources),
            source_id=source,
            owner=owners.__getitem__,
        )

    def _preflight(
        self, project: str, agent: str, *, claim: bool = True, stage: str | None = None
    ) -> tuple[Wiring, str]:
        """Everything that can refuse a run, before anything is created.

        Order matters: a run that fails its preflight must leave NO folder
        behind, or the run list fills with empty runs that never happened.
        With `claim=False` it only refuses: the cheap check before the
        environment check, which is done again, with the claim, after it.
        With `stage` (a stage run), the stage must be a folder of the
        current workflow, checked before the model.
        """
        self._refuse_while_stopping()
        self._refuse_during_sync(project)
        self._require_agent(project, agent)
        if stage is not None:
            self._require_stage(project, agent, stage)
        settings = self._store.agent_settings(project, agent)
        if not settings.model:
            raise PathError(
                "model_not_configured",
                f"Agent {agent!r} has no model. Choose one in the agent's settings.",
            )
        self._config.entry(settings.model)  # 404 now rather than mid-run
        wiring = resolve_wiring(self._store.get_project(project), f"agents/{agent}")
        if self.active_run_for(project, agent) or f"{project}/{agent}" in self._starting:
            raise PathError("run_in_progress", f"Agent {agent!r} already has a run in progress")
        if claim:
            # Reserved here, with no await between the check and the claim.
            self._starting.add(f"{project}/{agent}")
        return wiring, settings.model

    def _mint_run_id(self, project: str, agent: str, kind: RunKind) -> str:
        """A new run id, held in `_kinds` from now on. Held ids count as
        taken: an agent run and a script run of one agent can start in the
        same second, before either has its folder."""
        base = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        prefix = f"{project}/{agent}/"
        taken = {run.run_id for run in self._store.list_runs(project, agent)} | {
            key[len(prefix):] for key in self._kinds if key.startswith(prefix)
        }
        run_id = base
        suffix = 2
        while run_id in taken:
            run_id = f"{base}-{suffix}"
            suffix += 1
        self._kinds[f"{prefix}{run_id}"] = kind
        return run_id

    def _release(self, project: str, agent: str, kind: RunKind, run_id: str | None) -> None:
        """Give back what a start holds, when it is refused before its run
        spawns, or when its run ends: the minted id, and the agent's claim
        for a workflow run (agent or stage)."""
        if run_id is not None:
            self._kinds.pop(f"{project}/{agent}/{run_id}", None)
        if kind in WORKFLOW_KINDS:
            self._starting.discard(f"{project}/{agent}")

    def _spawn(
        self, state: RunState, author: Author, drive: Callable[[], Awaitable[None]]
    ) -> None:
        key = f"{state.project}/{state.agent}/{state.run_id}"
        self._kinds[key] = state.kind

        async def supervise() -> None:
            inner = asyncio.create_task(drive())
            self._inner[key] = inner
            if self._stopping:
                # Spawned after `stop()` cancelled the live runs: this one
                # stops the same way.
                inner.cancel()
            try:
                await inner
            except asyncio.CancelledError:
                if self._stopping:
                    # The backend is stopping (BUG-027). Logged here, not in
                    # `_drive`: a task cancelled before its first step never
                    # runs its own except arm, and this supervisor is never
                    # the one cancelled. run.json is not rewritten: it reads
                    # back as interrupted, a status derived on read.
                    await self._log_stop(state, author)
                    return
                # The INNER task was cancelled by `cancel()`; this supervisor
                # was not, so it can still await the writes that record it.
                # Driving cancellation this way is what makes "cancelled"
                # honest — the alternative is a status written by a task that
                # is itself being torn down.
                await self._finish(state, "cancelled", "Cancelled by the user", author)
            except BaseException as exc:  # noqa: BLE001
                # Last line of defence. `_drive` already ends the run on every
                # exception it can see; this covers the ones it cannot — a
                # failure inside its own error handling, or inside _finish. A
                # run left "running" by a backend that is still up is a record
                # that lies, so the last thing this task does is make the file
                # say something true.
                try:
                    await self._finish(
                        state,
                        "failed",
                        self._config.redactor()(f"{type(exc).__name__}: {exc}"),
                        author,
                    )
                except Exception:
                    # If even that write fails the disk is the problem; the
                    # run folder is still on disk for a human to read.
                    pass
            finally:
                # A script's write into the workspace is the run's record. The
                # run reconciles its workspace itself, while the watcher still
                # sees it as live, so nothing it wrote can surface later as a
                # reversible disk edit. After a cancel this runs as soon as
                # the worker request is closed, not after the kill: the worker
                # sends SIGKILL to the script's group at once when it sees the
                # request close, but a write in that moment can land after
                # this reconcile and reach the watcher as a disk edit.
                try:
                    await self._store.reconcile_folder(
                        state.project, f"agents/{state.agent}/workspace", author
                    )
                except Exception:  # noqa: BLE001
                    log.exception("run %s: reconciling the workspace failed", key)
                self._inner.pop(key, None)
                self._tasks.pop(key, None)
                self._script_sections.discard(key)
                self._release(state.project, state.agent, state.kind, state.run_id)

        self._tasks[key] = asyncio.create_task(supervise())

    async def _drive_stage(self, state: RunState, wiring: Wiring, author: Author) -> None:
        """A stage run's task (Pass 8): its warnings in run.log, the copy
        when it has not ended, then the one stage, as `_drive` drives each
        stage. A copy that fails ends the run `failed`, with a reason that
        names the file; the stage stays `pending`, and Resume copies again.
        The record's warnings are logged one time, at the first start (SPEC
        §3): a resume has `resumed_at`."""
        record = state.stage_run
        assert record is not None
        if state.resumed_at is None:
            for line in record.warnings:
                await self._append(
                    state.project, state.agent, state.run_id, RUN_LOG_FILE,
                    log_line(_now(), "warn", line), author,
                )
        if not record.copy_done:
            if not await self._copy_step(state, author):
                return
        await self._drive(state, wiring, author, 0)

    async def _copy_step(self, state: RunState, author: Author) -> bool:
        """Copy the declared results of the earlier stages from the source
        run into this run folder: one `CopyRunFiles`, authored by the run,
        never undoable. False when the copy failed: the run is then ended
        `failed`, with a reason that names the file.

        Only the copy itself is a failed copy. When it ended, the record says
        so and how much was copied, then run.json and the `[copy]` line are
        written: an error in those writes is an infrastructure failure of
        the run, which the supervisor in `_spawn` records."""
        record = state.stage_run
        assert record is not None and record.source is not None
        folders = ", ".join(stage.folder for stage in record.copied)
        targets = list(_copy_targets(record.copied))
        if targets:
            try:
                result = await self._store.apply(
                    CopyRunFiles(
                        project=state.project,
                        agent=state.agent,
                        run_id=state.run_id,
                        source_run=record.source,
                        paths=targets,
                    ),
                    author,
                )
            except (PathError, OSError) as exc:
                detail = exc.message if isinstance(exc, PathError) else exc.strerror or str(exc)
                reason = self._config.redactor()(
                    f"The copy from run {record.source} failed: {_sentence(detail)}"
                )
                await self._finish(state, "failed", reason, author)
                return False
            sizes = self._store.regular_file_sizes(state.project, result.changed_paths)
            record.copied_files = len(result.changed_paths)
            record.copied_bytes = sum(size or 0 for size in sizes.values())
            line = (
                f"{files_text(record.copied_files)}, {size_text(record.copied_bytes)} from run "
                f"{record.source} ({folders})"
            )
        else:
            line = f"no file to copy from run {record.source} ({folders})"
        record.copy_done = True
        await self._persist(state, author)
        await self._append(
            state.project, state.agent, state.run_id, RUN_LOG_FILE,
            log_line(_now(), "copy", line), author,
        )
        return True

    async def _drive(
        self, state: RunState, wiring: Wiring, author: Author, from_index: int
    ) -> None:
        await self._notify(state)
        adapter = self._models.adapter_for(state.model["label"])
        # Resolved once for the run: every tool result, log line, report
        # section and stored reason below goes through it (Phase 8B final
        # review — `ModelError.message` can hold a provider's response body).
        redact = self._config.redactor()
        # A stale upstream Output does not stop the run (C12): each start
        # and each resume says so, from the wiring it resolved.
        for line in _upstream_warnings(wiring):
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE,
                log_line(_now(), "warn", redact(line)), author,
            )
        # A stage run's earlier results are its copies (Pass 8); it has no
        # stage of its own before `from_index`.
        copied = state.stage_run.copied if state.stage_run is not None else []
        produced: list[str] = [path for stage in copied for path in stage.outputs] + [
            path for stage in state.stages[:from_index] for path in stage.outputs
        ]

        for index in range(from_index, len(state.stages)):
            stage = state.stages[index]
            # The rails are read at EVERY stage's start (BUG-006, CR-005
            # delta 7): an edit in Settings applies to the next stage of a
            # run in flight, and run.json records what this stage ran under.
            defaults = self._config.app_settings().defaults
            settings = self._store.agent_settings(state.project, state.agent)
            budget = Budget(
                max_iterations=settings.budgets.max_iterations or defaults.max_iterations,
                stage_token_budget=settings.budgets.stage_token_budget or defaults.stage_token_budget,
            )
            limits = ScriptLimits(
                timeout_s=defaults.script_timeout_s,
                memory_cap_mb=defaults.script_memory_cap_mb,
                output_cap_bytes=defaults.script_output_cap_bytes,
            )
            # Read once for the stage attempt: one MaskState lives for the
            # attempt, and its settings must not change under it.
            masking = MaskingSettings(**defaults.masking.model_dump())
            # The trigger comes from the context window of the stage's model
            # entry (none when the entry is gone: the flat trigger).
            trigger = trigger_tokens(masking, self._config.context_window(state.model["label"]))
            state.budget = budget
            state.script_limits = limits
            state.masking_settings = defaults.masking.model_copy()
            state.masking_trigger_tokens = trigger
            # The same for compaction (Pass 7): one CompactState lives for
            # the attempt. Its trigger also takes the model's output limit
            # into account; no context window gives None, and then only the
            # provider's refusal starts a compaction.
            compaction = CompactionSettings(**defaults.compaction.model_dump())
            compaction_at = compaction_trigger(
                compaction, self._config.context_window(state.model["label"]), adapter.max_tokens
            )
            state.compaction_settings = defaults.compaction.model_copy()
            state.compaction_trigger_tokens = compaction_at
            # Read before the reset below: what a resumed stage is told about
            # the attempt before it (BUG-033).
            previous = (
                PreviousAttempt(
                    attempt=stage.attempts, ended_by=stage.ended_by, reason=stage.reason
                )
                if stage.attempts
                else None
            )
            stage.status = "running"
            stage.attempts += 1
            stage.started_at = _now()
            # Both describe the latest attempt only (W2): a cancelled or
            # interrupted attempt sets no reason of its own, and without the
            # reset the next resume would report an older attempt's message
            # as this one's. A stage that succeeds on a retry keeps none.
            stage.ended_by = None
            stage.reason = None
            stage.attempt_iterations = 0
            stage.attempt_usage = Usage()
            stage.attempt_cache_reported = False
            await self._persist(state, author)

            try:
                outcome = await self._run_stage(
                    state, wiring, stage, index, budget, limits, adapter, produced, author,
                    settings, previous, redact, masking, trigger, compaction, compaction_at,
                )
            except (WorkerUnavailable, WorkerRefused) as exc:
                # SPEC §5's infrastructure breakage (Phase 8B): the worker gave
                # no usable answer, or refused a path the scope gate accepted.
                # Named, and never a tool result — it is not the agent's work.
                stage.status = "failed"
                stage.ended_by = "infrastructure"
                stage.finished_at = _now()
                if isinstance(exc, WorkerRefused):
                    log.error("script worker refused a request: %s", exc.code)
                    stage.reason = f"script worker refused ({exc.code})"
                    section = "The script worker refused the request."
                else:
                    stage.reason = redact(
                        f"script worker unavailable ({self._executor.socket}): {exc}"
                    )
                    section = "The script worker was not available."
                await self._write_section(state, stage, section, author)
                await self._finish(state, "failed", stage.reason, author)
                return
            except ModelError as exc:
                # SPEC §5's third failure cause. The cause is named, not
                # flattened into "the run failed".
                stage.status = "failed"
                stage.ended_by = "model_error"
                stage.finished_at = _now()
                stage.reason = redact(f"{exc.kind}: {exc.message}")
                await self._write_section(state, stage, "The model call did not complete.", author)
                await self._finish(state, "failed", stage.reason, author)
                return
            except Exception as exc:  # noqa: BLE001 — see below
                # Anything else is a bug in Wocai, not in the agent's work. It
                # still has to end the run LOUDLY: without this arm the
                # exception escapes into the task, `run.json` is left saying
                # "running", and the run reads back as "interrupted" with a
                # reason about a backend that never stopped — a record that
                # lies about what happened, which is the one thing a run
                # report may not do.
                stage.status = "failed"
                stage.ended_by = "internal_error"
                stage.finished_at = _now()
                stage.reason = redact(f"{type(exc).__name__}: {exc}")
                await self._write_section(
                    state, stage, "The run hit an internal error and stopped here.", author
                )
                await self._finish(state, "failed", stage.reason, author)
                return

            stage.finished_at = _now()
            # Usage and iterations were accumulated live by the observer in
            # _run_stage (BUG-012) — the one accumulator. Adding
            # `outcome.usage` here again would double-count every stage and
            # fire the budget rail early; the test pins the two equal.
            stage.usage_known = stage.usage_known and outcome.usage_known
            state.usage_known = state.usage_known and outcome.usage_known
            stage.ended_by = _ENDED_BY[outcome.status]

            if outcome.status == "finished":
                stage.status = "finished"
                stage.outputs = outcome.outputs
                produced.extend(outcome.outputs)
                await self._write_section(state, stage, redact(outcome.report or ""), author)
                await self._persist(state, author)
                continue

            stage.status = "failed"
            stage.reason = redact(outcome.reason) if outcome.reason is not None else None
            await self._write_section(
                state, stage, redact(outcome.report or outcome.reason or ""), author
            )
            await self._finish(state, "failed", stage.reason, author)
            return

        await self._finish(state, "finished", None, author)

    async def _run_stage(
        self, state, wiring, stage, index, budget, limits, adapter, produced, author, settings,
        previous: PreviousAttempt | None, redact: Callable[[str], str],
        masking: MaskingSettings, trigger: int,
        compaction: CompactionSettings, compaction_at: int | None,
    ) -> LoopOutcome:
        """`settings` is the agent's settings `_drive` already read for this
        stage's budget — passed in rather than re-read, so one stage is
        driven by one version of `agent.json` (TASK-052 review finding).
        `redact` is the run's redactor, resolved once in `_drive`.
        `masking` is the masking rails `_drive` read for this attempt, and
        `trigger` the request size, in tokens, that starts a clearing.
        `compaction` and `compaction_at` are the same for compaction
        (Pass 7); a trigger of None: no proactive compaction."""
        folder = f"agents/{state.agent}/workflow/{stage.folder}"
        run_folder = run_dir(state.agent, state.run_id)
        run_files = self._list_run_folder(state.project, run_folder)
        workspace = self._safe_list(state.project, f"agents/{state.agent}/workspace")
        scripts = self._safe_list(state.project, f"{folder}/scripts")
        messages = build_stage_context(
            soul=self._store.read_file(state.project, f"agents/{state.agent}/soul.md").text or "",
            rules=self._store.read_file(state.project, f"{folder}/rules.md").text or "",
            agent=state.agent,
            stage_folder=stage.folder,
            position=stage_position(state, index),
            run_folder=run_folder,
            manifest=Manifest(
                deliverables=tuple(
                    Deliverable(name=entry.name, description=entry.description)
                    for entry in settings.outputs
                ),
                inputs=tuple(wiring.inputs),
                upstream=tuple(wiring.upstream),
                prior_outputs=tuple(produced),
                run_files=tuple(run_files.paths),
                run_files_cut=run_files.truncated,
                run_files_hidden=run_files.skipped,
                workspace_files=tuple(workspace.paths),
                workspace_hidden=workspace.skipped,
                stage_scripts=tuple(scripts.paths),
                stage_scripts_hidden=scripts.skipped,
                stage_run=state.stage_run is not None,
                prior_source=state.stage_run.source if state.stage_run is not None else None,
            ),
            previous=previous,
        )
        toolset = AgentToolset(
            store=self._store,
            scope=AgentScope(
                project_root=self._store.project_root(state.project),
                agent=state.agent,
                run_id=state.run_id,
                inputs=tuple(wiring.inputs),
                upstream=tuple(wiring.upstream),
            ),
            executor=self._executor,
            limits=limits,
            project=state.project,
            agent=state.agent,
            run_id=state.run_id,
            author=author,
            redact=redact,
            holds_secret=self._config.contains_secret,
        )
        # Iterations are cumulative across attempts (StageState's rule); the
        # loop counts from 1 within this attempt.
        base_iterations = stage.iterations

        def add_spend(event: LoopEvent, usage: Usage) -> None:
            # The one accumulator (BUG-012): run.json and run.changed carry
            # each call's spend now, not when the stage ends — and a backend
            # that dies mid-stage leaves a record of what was already spent
            # (BUG-010). A main call's spend comes on its "iteration" event,
            # a summary call's on its "compact" event.
            stage.usage = stage.usage + usage
            stage.usage_known = stage.usage_known and event.usage_reported
            stage.cache_reported = stage.cache_reported or event.cache_reported
            stage.attempt_usage = stage.attempt_usage + usage
            stage.attempt_cache_reported = stage.attempt_cache_reported or event.cache_reported
            state.usage = state.usage + usage
            state.usage_known = state.usage_known and event.usage_reported
            state.cache_reported = state.cache_reported or event.cache_reported

        async def observe(event: LoopEvent) -> None:
            spend = (
                f" [{event.usage.prompt_tokens}p/{event.usage.completion_tokens}c]"
                if event.usage is not None
                else ""
            )
            text = log_line(
                _now(),
                event.kind,
                f"{stage.folder} #{event.iteration} {event.detail}{spend}",
            )
            if event.streams is not None:
                # The script's own output, under the line of its result (R4).
                # One append: a reader of run.log never sees the result line
                # without the lines that continue it.
                text += _stream_block(event.streams)
            if event.kind == "compact":
                # The summary text, under its [compact] line, in the same
                # append. run.log is the one file that holds it (C12).
                text += summary_lines(event.summary)
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE, text, author
            )
            if event.kind == "iteration" and event.usage is not None:
                add_spend(event, event.usage)
                stage.iterations = base_iterations + event.iteration
                stage.attempt_iterations = event.iteration
                await self._persist(state, author)
            if event.kind == "compact" and event.compaction is not None:
                # A summary call is not an iteration, but its tokens are
                # spend. A failed call with no spend (a ModelError) adds
                # nothing and leaves the spend known (ruling R6). The record
                # is persisted now, as a clearing is.
                if event.usage is not None:
                    add_spend(event, event.usage)
                stage.compactions.append(
                    StageCompaction(attempt=stage.attempts, **event.compaction.model_dump())
                )
                await self._persist(state, author)
            if event.kind == "mask" and event.mask is not None:
                # Persisted now: a section written at resume, after a
                # backend stop, lists the clearings of its attempt.
                stage.masking.append(
                    MaskRecord(
                        attempt=stage.attempts,
                        iteration=event.iteration,
                        count=event.mask.count,
                        estimated_tokens=event.mask.estimated_tokens,
                    )
                )
                await self._persist(state, author)

        return await run_loop(
            adapter=adapter,
            messages=messages,
            toolset=toolset,
            redact=redact,
            budget=budget,
            observer=observe,
            masking=masking,
            trigger_tokens=trigger,
            clearable=CLEARABLE,
            context_window=self._config.context_window(state.model["label"]),
            compaction=compaction,
            compaction_trigger=compaction_at,
            unit="stage",
        )

    async def _drive_script(self, state: RunState, script: Path, author: Author) -> None:
        """One script, in the project's environment, with the run folder as
        its cwd. A script that crashes or runs too long is a failed run with
        a complete record; a worker with no usable answer is infrastructure
        breakage, named as such."""
        record = state.script
        assert record is not None and state.script_limits is not None
        redact = self._config.redactor()
        root = self._store.project_root(state.project)
        folder = run_dir(state.agent, state.run_id)
        await self._append(
            state.project, state.agent, state.run_id, RUN_LOG_FILE,
            log_line(_now(), "script", redact(self._command(record))),
            author,
        )
        try:
            result = await self._executor.run(
                project_root=root,
                script=script,
                cwd=root / folder,
                args=record.args,
                limits=state.script_limits,
            )
        except (WorkerUnavailable, WorkerRefused) as exc:
            record.ended = "infrastructure"
            if isinstance(exc, WorkerRefused):
                log.error("script worker refused a request: %s", exc.code)
                reason = f"script worker refused ({exc.code})"
            else:
                reason = redact(f"script worker unavailable ({self._executor.socket}): {exc}")
            await self._finish(state, "failed", reason, author)
            return
        # Whole streams, not the tool result's excerpt: stdout.txt and
        # stderr.txt are the record. Written, not appended, so each holds
        # the stream only, even if the script made a file of that name.
        streams = ScriptStreams.from_result(result).redacted(redact)
        for name, text in (("stdout.txt", streams.stdout), ("stderr.txt", streams.stderr)):
            await self._store.apply(
                WriteFile(project=state.project, path=f"{folder}/{name}", text=text),
                author,
            )
        # The end of each stream in run.log too, under the [script] line (R4).
        # The worker does not stream, so they come one time, at the end.
        block = _stream_block(streams)
        if block:
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE, block, author
            )
        record.exit_code = result.exit_code
        record.duration_s = result.duration_s
        # `killed` without a timeout: the script exited, and a process it
        # started still held its output and was killed (security I-2). Not
        # a clean end, whatever the exit code says.
        record.ended = "timeout" if result.timed_out else "killed" if result.killed else "exit"
        made = self._store.list_script_made(
            state.project, state.agent, state.run_id, max_entries=SCRIPT_MADE_CAP
        )
        record.made, record.made_truncated, record.made_hidden = made
        if record.ended == "exit" and result.exit_code == 0:
            await self._finish(state, "finished", None, author)
            return
        if record.ended == "timeout":
            why = f"timed out after {state.script_limits.timeout_s:.0f} s"
        elif record.ended == "killed":
            why = (
                f"exit code {result.exit_code}, but a process the script started was "
                "still running and was killed"
            )
        else:
            why = f"exit code {result.exit_code}"
        await self._finish(state, "failed", why, author)

    @staticmethod
    def _command(record: ScriptRecord) -> str:
        """The command line as a shell would read it; the cwd is the run folder."""
        return shlex.join(["python", record.path, *record.args])

    async def _write_script_section(self, state: RunState, author: Author) -> None:
        """The run's one `## Script` section; a second call writes nothing."""
        record = state.script
        assert record is not None
        key = f"{state.project}/{state.agent}/{state.run_id}"
        if key in self._script_sections:
            return
        self._script_sections.add(key)
        await self._append(
            state.project, state.agent, state.run_id, RUN_REPORT_FILE,
            "\n" + self._config.redactor()(
                script_section(
                    when=_today(),
                    command=self._command(record),
                    exit_code=record.exit_code,
                    ended=record.ended,
                    duration_s=record.duration_s,
                    made=record.made,
                    made_truncated=record.made_truncated,
                    made_hidden=record.made_hidden,
                )
            ),
            author,
        )

    def _list_run_folder(self, project: str, run_folder: str) -> FolderWalk:
        """The run folder, breadth first, at most RUN_FILES_CAP entries, as a
        `FolderWalk`: `truncated` says the list stopped at the cap, and
        `skipped` counts the names the app cannot use. `walk_dir` never
        enters a symlinked folder. An empty walk when the folder cannot be
        read."""
        try:
            return self._store.walk_dir(project, run_folder, max_entries=RUN_FILES_CAP)
        except PathError:
            return FolderWalk([], False, 0)

    def _safe_list(self, project: str, relpath: str) -> FolderNames:
        try:
            return self._store.list_dir(project, relpath)
        except PathError:
            return FolderNames([], 0)

    async def _write_section(self, state, stage, report: str, author: Author) -> None:
        await self._append(
            state.project,
            state.agent,
            state.run_id,
            RUN_REPORT_FILE,
            "\n"
            + stage_section(
                stage_folder=stage.folder,
                when=_today(),
                status=stage.status,
                attempt=stage.attempts,
                report=report or "(the agent recorded no account of this stage)",
                outputs=tuple(stage.outputs),
                attempt_iterations=stage.attempt_iterations,
                attempt_usage=stage.attempt_usage,
                total_iterations=stage.iterations,
                total_usage=stage.usage,
                usage_known=stage.usage_known,
                cache_reported=stage.cache_reported,
                attempt_cache_reported=stage.attempt_cache_reported,
                clearings=_clearings(stage),
                compactions=_compactions(stage),
            ),
            author,
        )

    async def _log_stop(self, state: RunState, author: Author) -> None:
        running = next((stage.folder for stage in state.stages if stage.status == "running"), None)
        if state.kind == "script":
            where = "during the script"
        elif state.stage_run is not None and not state.stage_run.copy_done:
            where = "during the copy"
        elif running:
            where = f"during {running}"
        else:
            where = "before its next stage began"
        await self._append(
            state.project, state.agent, state.run_id, RUN_LOG_FILE,
            log_line(_now(), "stop", f"backend stopped {where}; run interrupted"),
            author,
        )

    async def _finish(
        self, state: RunState, status: str, reason: str | None, author: Author
    ) -> None:
        state.status = status  # type: ignore[assignment]
        state.finished_at = _now()
        state.reason = reason
        if state.script is not None:
            # A script run has no stages: its one section, written here,
            # says how it ended. No `ended` yet: the user cancelled it, or
            # something `_drive_script` does not catch stopped it. A cancel
            # that lands after the end was known keeps that end.
            if state.script.ended is None:
                state.script.ended = "cancelled" if status == "cancelled" else "infrastructure"
            await self._write_script_section(state, author)
        record = state.stage_run
        unstarted = record is not None and all(stage.attempts == 0 for stage in state.stages)
        if record is not None and unstarted:
            # A stage run that ends before its stage started (Pass 8): in
            # the copy, or after it. The stage has no section. The header
            # above says what was to be copied; this line says that the
            # stage did not run, and why.
            await self._append(
                state.project, state.agent, state.run_id, RUN_REPORT_FILE,
                f"\nStage {record.stage} did not run. {_sentence(reason or status)}\n",
                author,
            )
        if state.script is not None or unstarted:
            # No stage section tells how the run ended: run.log does.
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE,
                log_line(_now(), "end", f"{status}: {reason}" if reason else status),
                author,
            )
        if status == "cancelled":
            for stage in state.stages:
                if stage.status == "running":
                    stage.status = "cancelled"
                    stage.ended_by = "cancelled"
                    stage.reason = reason
                    stage.finished_at = state.finished_at
                    # A cancelled stage gets its section like any other. The
                    # report is the trail (SPEC §5.4); a run that stops and
                    # leaves nothing but a header does not say what happened.
                    await self._write_section(
                        state, stage, "Cancelled before this stage finished.", author
                    )
        # Runs never write the canvas (SPEC §5 step 5): the terminal run.json
        # is what the agent's Outputs resolve through, and writing it is what
        # refreshes them.
        await self._persist(state, author)

    async def _persist(self, state: RunState, author: Author) -> None:
        await self._store.apply(
            WriteRunState(
                project=state.project, agent=state.agent, run_id=state.run_id, state=state
            ),
            author,
        )
        await self._notify(state)

    async def _append(
        self, project: str, agent: str, run_id: str, name: str, text: str, author: Author
    ) -> None:
        await self._store.apply(
            AppendFile(project=project, path=f"{run_dir(agent, run_id)}/{name}", text=text),
            author,
        )

    async def _notify(self, state: RunState) -> None:
        if self._emit is not None:
            await self._emit(state.project, state)
