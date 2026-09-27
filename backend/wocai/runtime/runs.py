from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone

from wocai.models.types import ModelError, Usage
from wocai.runtime.context import Deliverable, Manifest, PreviousAttempt, build_stage_context
from wocai.runtime.loop import LoopEvent, LoopOutcome, run_loop
from wocai.runtime.report import log_line, report_header, stage_section
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import AgentToolset
from wocai.runtime.wiring import Wiring, resolve_wiring
from wocai.runtime.worker_client import WorkerClient, WorkerRefused, WorkerUnavailable
from wocai.store.commands import (
    AppendFile,
    Author,
    CreateRunFolder,
    WriteRunState,
)
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.runstate import (
    RUN_LOG_FILE,
    RUN_REPORT_FILE,
    Budget,
    RunState,
    StageState,
    run_dir,
)
from wocai.store.store import ProjectStore
from wocai.worker.schema import ScriptLimits

log = logging.getLogger(__name__)

RESUMABLE = {"failed", "interrupted", "cancelled"}

RUN_FILES_CAP = 50
"""Entries of the run folder named in a stage's context. A run folder can hold
hundreds of extracted files; the context names the first ones, breadth
first, and says the list was cut (BUG-033)."""

_ENDED_BY: dict[str, str] = {
    "finished": "finish_stage",
    "failed": "fail_stage",
    "budget_exhausted": "budget",
    "iterations_exhausted": "iterations",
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


class RunManager:
    """Turns a graph into a run and drives it (SPEC §5).

    A run is a background asyncio task: `start` returns as soon as the run
    folder exists and the first state is written, so the UI renders "running"
    immediately rather than holding an HTTP request open for minutes.
    """

    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        models,
        executor: WorkerClient,
        emit=None,
    ) -> None:
        self._store = store
        self._config = config
        self._models = models
        self._executor = executor
        self._emit = emit
        self._tasks: dict[str, asyncio.Task] = {}
        self._inner: dict[str, asyncio.Task] = {}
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

    def active_run_for(self, project: str, agent: str) -> str | None:
        prefix = f"{project}/{agent}/"
        return next((key.split("/")[2] for key in self._tasks if key.startswith(prefix)), None)

    def assert_no_live_run(self, project: str, agent: str | None = None) -> None:
        """Refuse a structural edit while a run holds these folder names.

        A run resolves stage folders at start and writes into
        `agents/<a>/runs/<id>/` for minutes. Renaming the agent, renumbering
        its stages or deleting the project mid-run leaves a run whose report
        names paths that no longer exist. Called by the structural routes and
        by the Assistant's canvas tools — one check, two callers.
        """
        if agent is not None:
            live = self.active_run_for(project, agent)
            if live is None and f"{project}/{agent}" in self._starting:
                # Reserved by `start()` and not yet spawned: live all the same.
                live = "(starting)"
        else:
            live = next(iter(self.live_run_ids(project)), None)
        if live:
            raise PathError(
                "run_in_progress",
                f"Run {live} is in progress. Wait for it to finish or cancel it before "
                "renaming, reordering or deleting anything it is using.",
            )

    async def start(self, project: str, agent: str, requested_by: Author) -> RunState:
        """`requested_by` is the human who asked (the inert auth seam); every
        write the run then performs is authored by the run itself."""
        wiring, model_label = self._preflight(project, agent)
        entry = self._config.entry(model_label)
        stages = self._store.stage_folders(project, agent)
        if not stages:
            raise PathError(
                "upstream_not_produced",
                f"Agent {agent!r} has no stages — add one before running it.",
            )
        run_id = self._mint_run_id(project, agent)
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
                run_id=run_id, agent=agent, model=state.model, created_at=state.created_at
            ),
            author,
        )
        await self._persist(state, author)
        self._spawn(state, wiring, author, from_index=0)
        return state

    async def resume(
        self, project: str, agent: str, run_id: str, requested_by: Author
    ) -> RunState:
        author = _runtime_author(run_id)
        self._refuse_while_stopping()
        if self.active_run_for(project, agent):
            raise PathError("run_in_progress", f"Agent {agent!r} already has a run in progress")
        state = self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))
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

        # Re-resolve wiring (CR-002 delta E): SPEC §6's repair flow explicitly
        # fixes a bad input or a bad connection and then re-runs from the
        # failed stage, which only works if the graph is read again here.
        wiring, model_label = self._preflight(project, agent)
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
        if was == "interrupted":
            # The attempt a backend stop ended never got its section (BUG-010).
            # Written now, at resume, because resume is the first moment the
            # runtime legitimately writes in this run folder again; a run
            # that is never resumed keeps its derived status and no section
            # (CR-005 delta 6). The attempt's own figures and the stage totals
            # were both persisted live by _run_stage, so the closing line is
            # honest after a restart.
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
        self._spawn(state, wiring, author, from_index=index)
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

    def _preflight(self, project: str, agent: str) -> tuple[Wiring, str]:
        """Everything that can refuse a run, before anything is created.

        Order matters: a run that fails its preflight must leave NO folder
        behind, or the run list fills with empty runs that never happened.
        """
        self._refuse_while_stopping()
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
        # Reserved here, with no await between the check and the claim.
        self._starting.add(f"{project}/{agent}")
        return wiring, settings.model

    def _mint_run_id(self, project: str, agent: str) -> str:
        base = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        existing = {run.run_id for run in self._store.list_runs(project, agent)}
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    def _spawn(self, state: RunState, wiring: Wiring, author: Author, from_index: int) -> None:
        key = f"{state.project}/{state.agent}/{state.run_id}"

        async def supervise() -> None:
            inner = asyncio.create_task(self._drive(state, wiring, author, from_index))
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
                self._starting.discard(f"{state.project}/{state.agent}")

        self._tasks[key] = asyncio.create_task(supervise())

    async def _drive(
        self, state: RunState, wiring: Wiring, author: Author, from_index: int
    ) -> None:
        await self._notify(state)
        adapter = self._models.adapter_for(state.model["label"])
        # Resolved once for the run: every tool result, log line, report
        # section and stored reason below goes through it (Phase 8B final
        # review — `ModelError.message` can hold a provider's response body).
        redact = self._config.redactor()
        produced: list[str] = [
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
            state.budget = budget
            state.script_limits = limits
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
            await self._persist(state, author)

            try:
                outcome = await self._run_stage(
                    state, wiring, stage, index, budget, limits, adapter, produced, author,
                    settings, previous, redact,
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
    ) -> LoopOutcome:
        """`settings` is the agent's settings `_drive` already read for this
        stage's budget — passed in rather than re-read, so one stage is
        driven by one version of `agent.json` (TASK-052 review finding).
        `redact` is the run's redactor, resolved once in `_drive`."""
        folder = f"agents/{state.agent}/workflow/{stage.folder}"
        run_folder = run_dir(state.agent, state.run_id)
        run_files, run_files_cut = self._list_run_folder(state.project, run_folder)
        messages = build_stage_context(
            soul=self._store.read_file(state.project, f"agents/{state.agent}/soul.md").text or "",
            rules=self._store.read_file(state.project, f"{folder}/rules.md").text or "",
            agent=state.agent,
            stage_folder=stage.folder,
            position=(index + 1, len(state.stages)),
            run_folder=run_folder,
            manifest=Manifest(
                deliverables=tuple(
                    Deliverable(name=entry.name, description=entry.description)
                    for entry in settings.outputs
                ),
                inputs=tuple(wiring.inputs),
                upstream=tuple(wiring.upstream),
                prior_outputs=tuple(produced),
                run_files=tuple(run_files),
                run_files_cut=run_files_cut,
                workspace_files=tuple(
                    self._safe_list(state.project, f"agents/{state.agent}/workspace")
                ),
                stage_scripts=tuple(self._safe_list(state.project, f"{folder}/scripts")),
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
        )
        # Iterations are cumulative across attempts (StageState's rule); the
        # loop counts from 1 within this attempt.
        base_iterations = stage.iterations

        async def observe(event: LoopEvent) -> None:
            spend = (
                f" [{event.usage.prompt_tokens}p/{event.usage.completion_tokens}c]"
                if event.usage is not None
                else ""
            )
            await self._append(
                state.project,
                state.agent,
                state.run_id,
                RUN_LOG_FILE,
                log_line(
                    _now(),
                    event.kind,
                    f"{stage.folder} #{event.iteration} {event.detail}{spend}",
                ),
                author,
            )
            if event.kind == "iteration" and event.usage is not None:
                # The one accumulator (BUG-012): run.json and run.changed
                # carry this call's spend now, not when the stage ends — and
                # a backend that dies mid-stage leaves a record of what was
                # already spent (BUG-010).
                stage.usage = stage.usage + event.usage
                stage.usage_known = stage.usage_known and event.usage_reported
                stage.iterations = base_iterations + event.iteration
                stage.attempt_usage = stage.attempt_usage + event.usage
                stage.attempt_iterations = event.iteration
                state.usage = state.usage + event.usage
                state.usage_known = state.usage_known and event.usage_reported
                await self._persist(state, author)

        return await run_loop(
            adapter=adapter,
            messages=messages,
            toolset=toolset,
            redact=redact,
            budget=budget,
            observer=observe,
        )

    def _list_run_folder(self, project: str, run_folder: str) -> tuple[list[str], bool]:
        """The run folder, breadth first, at most RUN_FILES_CAP entries; the
        flag says whether the list stopped at the cap. `walk_dir` never
        enters a symlinked folder."""
        try:
            return self._store.walk_dir(project, run_folder, max_entries=RUN_FILES_CAP)
        except PathError:
            return [], False

    def _safe_list(self, project: str, relpath: str) -> list[str]:
        try:
            return self._store.list_dir(project, relpath)
        except PathError:
            return []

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
            ),
            author,
        )

    async def _log_stop(self, state: RunState, author: Author) -> None:
        running = next((stage.folder for stage in state.stages if stage.status == "running"), None)
        where = f"during {running}" if running else "before its next stage began"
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
