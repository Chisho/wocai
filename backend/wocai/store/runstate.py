from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from wocai.models.types import Usage
from wocai.runtime.scripts import ScriptLimits
from wocai.store import confined
from wocai.store.config import Compaction, Masking
from wocai.store.paths import PathError

StageStatus = Literal[
    "pending", "running", "finished", "failed", "skipped", "cancelled", "interrupted"
]
RunStatus = Literal["pending", "running", "finished", "failed", "cancelled", "interrupted"]
TERMINAL_STATUSES = frozenset({"finished", "failed", "cancelled"})
"""The statuses a run writes when it ends. `interrupted` is derived on
read, never written (CR-002 delta H)."""
EndedBy = Literal[
    "finish_stage", "fail_stage", "budget", "iterations", "model_error", "internal_error",
    "infrastructure", "cancelled",
]
"""How a stage ended, machine-readable: what the UI's hard-stop message is
chosen by (CR-005 delta 5). The sentence stays in `reason`."""

RUN_STATE_FILE = "run.json"
RUN_REPORT_FILE = "run-report.md"
RUN_LOG_FILE = "run.log"

RUNTIME_OWNED = frozenset({RUN_STATE_FILE, RUN_REPORT_FILE, RUN_LOG_FILE})
"""Files inside a run folder that the runtime writes and the agent may not.

SPEC §5 gives the agent the whole run folder; this is the one carve-out
(delta C). The agent's account of a stage reaches the report through
`finish_stage` — letting it rewrite `run-report.md` directly would let a run
edit its own trail, and the trail is the point.

The runtime also writes the two `SCRIPT_STREAM_FILES` in a script run. They
are not in this set: an agent may write a file named `stdout.txt` in its own
run folder.
"""

SCRIPT_STREAM_FILES = frozenset({"stdout.txt", "stderr.txt"})
"""The files where a script run keeps the script's stdout and stderr."""

RunKind = Literal["agent", "script", "stage"]
WORKFLOW_KINDS = frozenset({"agent", "stage"})
"""The kinds that run a workflow (the whole one, or one stage of it)."""
ScriptEnd = Literal["exit", "timeout", "killed", "cancelled", "infrastructure"]


class Budget(BaseModel):
    """SPEC §11's two rails. App defaults, overridable per agent; `None` is
    "no limit" and the loop does not check that rail. Lives with the run
    record: run.json says what its stages ran under."""

    max_iterations: int | None
    stage_token_budget: int | None


class MaskRecord(BaseModel):
    """One clearing of old tool results in a stage (Phase 8D): the attempt
    and the iteration of that attempt whose model call it came before, how
    many results it cleared, and the estimate of the tokens it removed."""

    attempt: int
    iteration: int
    count: int
    estimated_tokens: int


CompactionTrigger = Literal["estimate", "provider"]
"""What started a compaction: the size estimate (the proactive path) or the
provider's refusal of the request (the reactive path)."""
CompactionOutcome = Literal["done", "failed"]


class CompactionRecord(BaseModel):
    """One compaction attempt: the summary call that replaced a span of old
    messages (Pass 7). Numbers and short codes only. The summary text is in
    the log, never here."""

    iteration: int
    trigger: CompactionTrigger
    messages: int
    """How many stored messages the summary replaces."""
    span_tokens: int
    summary_tokens: int
    usage: Usage = Field(default_factory=Usage)
    usage_reported: bool = True
    cache_reported: bool = False
    outcome: CompactionOutcome
    failure: str | None = Field(
        None, pattern=r"^(model_error:[a-z_]+|cut|stopped|empty|too_long)$"
    )

    @model_validator(mode="after")
    def _failure_matches_outcome(self) -> CompactionRecord:
        # A failed record names its failure; a done record has none.
        if (self.outcome == "failed") != (self.failure is not None):
            raise ValueError("a compaction failure is set exactly when the outcome is 'failed'")
        return self


class StageCompaction(CompactionRecord):
    """A compaction of a stage: the attempt it happened in (Pass 7)."""

    attempt: int


def compaction_failure_words(code: str) -> str:
    """The words for a failure code, as the log, the report and the chat show
    them. Raises ValueError for a code outside the list."""
    if code.startswith("model_error:") and len(code) > len("model_error:"):
        return f"the summary call failed ({code.removeprefix('model_error:')})"
    words = _FAILURE_WORDS.get(code)
    if words is None:
        raise ValueError(f"unknown compaction failure code: {code!r}")
    return words


_FAILURE_WORDS = {
    "cut": "the summary was cut at the output limit",
    "stopped": "the provider stopped the summary call",
    "empty": "the summary was empty",
    "too_long": "the summary was longer than half of the messages that it replaces",
}


class StageState(BaseModel):
    folder: str
    status: StageStatus = "pending"
    attempts: int = 0
    """Incremented per resume. `usage` and `iterations` below are CUMULATIVE
    across attempts; `reason` and `ended_by` describe the most recent one. A resume that overwrote
    them would erase the spend of the attempt that failed."""
    started_at: str | None = None
    finished_at: str | None = None
    iterations: int = 0
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    attempt_iterations: int = 0
    attempt_usage: Usage = Field(default_factory=Usage)
    """The latest attempt's own share of `iterations` and `usage`, reset at
    each attempt's start and kept live with them (BUG-033). The report's
    closing line gives both figures; an attempt the backend stop ended gets
    its section at resume, after a restart, so these live on disk."""
    cache_reported: bool = False
    """True once any call of the stage, in any attempt, reported cached
    tokens (Phase 8D). False: `usage.cached_tokens` is not known, not 0."""
    attempt_cache_reported: bool = False
    """True once a call of the latest attempt reported cached tokens. Reset
    with `attempt_usage`; the attempt figure of the report reads it, so an
    attempt with no cache field does not print "0 cached"."""
    masking: list[MaskRecord] = Field(default_factory=list)
    """Every clearing of the stage, in all attempts, in order. Kept live, so
    a section written at resume lists the clearings of its attempt."""
    compactions: list[StageCompaction] = Field(default_factory=list)
    """Every compaction of the stage, in all attempts, in order. Kept live, so
    a section written at resume lists the compactions of its attempt."""
    outputs: list[str] = Field(default_factory=list)
    reason: str | None = None
    ended_by: EndedBy | None = None


class ScriptRecord(BaseModel):
    """What one script run ran and how it ended (Phase 8C)."""

    path: str
    """Project-relative, under `agents/<agent>/`."""
    args: list[str]
    exit_code: int | None = None
    ended: ScriptEnd | None = None
    duration_s: float | None = None
    made: list[str] = Field(default_factory=list)
    """The names of the files the script made directly in the run folder,
    sorted; stdout.txt, stderr.txt and the runtime's own files left out.
    At most a cap of them."""
    made_truncated: bool = False
    """True when the script made more files than `made` names."""
    made_hidden: int = 0
    """Names in the run folder the app cannot use (SPEC §12), left out of
    `made`: not UTF-8, or a character Windows does not allow."""


class CopiedStage(BaseModel):
    """The results of one earlier stage, copied into a stage run (Pass 8)."""

    folder: str
    made_in: str
    """The run in which the stage finished, and where the files came from."""
    finished_at: str
    """When the stage finished in `made_in`."""
    outputs: list[str]
    """The declared paths of the stage, as paths of this run."""


class StageRunRecord(BaseModel):
    """What a stage run is and what it copied (Pass 8)."""

    stage: str
    position: int
    """1-based position of the stage in the workflow, and the stage count."""
    total: int
    source: str | None
    """The run that the results were copied from; None for the first stage."""
    copied: list[CopiedStage] = Field(default_factory=list)
    copy_done: bool = False
    """True once the copy ended. A stage run holds its copies only then."""
    copied_files: int = 0
    copied_bytes: int = 0
    warnings: list[str] = Field(default_factory=list)


class RunState(BaseModel):
    run_id: str
    project: str
    agent: str
    kind: RunKind
    """`agent`: a run of the agent's workflow. `script`: one script run with
    no model (Phase 8C). `stage`: one stage of the workflow, from the results
    of the earlier stages copied in (Pass 8). Required: an old run.json
    without it does not validate (R1, no legacy)."""
    status: RunStatus = "pending"
    created_at: str
    finished_at: str | None = None
    resumed_at: str | None = None
    model: dict[str, str] = Field(default_factory=dict)
    """`{"label": …, "name": …}` — the label alone stops being a record of what
    ran the moment someone edits the registry. No base URL, no key, ever."""
    inputs: list[str] = Field(default_factory=list)
    upstream: list[str] = Field(default_factory=list)
    stages: list[StageState] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    cache_reported: bool = False
    """True once any call of the run reported cached tokens (Phase 8D)."""
    reason: str | None = None
    budget: Budget | None = None
    script_limits: ScriptLimits | None = None
    masking_settings: Masking | None = None
    masking_trigger_tokens: int | None = None
    compaction_settings: Compaction | None = None
    compaction_trigger_tokens: int | None = None
    """The rails the latest stage ran under (`budget`, `script_limits`,
    `masking_settings` and `masking_trigger_tokens`, the request size in
    tokens that starts a clearing, from the model entry's context window or
    the flat trigger; `compaction_settings` and `compaction_trigger_tokens`,
    the request size in tokens that starts a compaction, or None when the
    model has no context window), resolved from agent.json and the
    app defaults at that stage's start and written here at that moment, so
    the spend counter's denominator is what the loop enforces. A record,
    like `model`: a later edit of the settings does not rewrite it."""
    script: ScriptRecord | None = None
    """Set on a `script` run only."""
    stage_run: StageRunRecord | None = None
    """Set on a `stage` run only."""

    @model_validator(mode="after")
    def _stage_run_matches_kind(self) -> RunState:
        # The record is there exactly for a stage run.
        if (self.kind == "stage") != (self.stage_run is not None):
            raise ValueError("stage_run is set exactly when kind is 'stage'")
        return self

    # No `agent_path` property here. `api.runs.RunView` declares it as a real
    # field, and a property of the same name on the parent shadows it — pydantic
    # warns, and one of the two would silently win. The API shape is the one
    # place that needs it, so it is the one place that defines it.


def runs_dir(agent: str) -> str:
    return f"agents/{agent}/runs"


def run_dir(agent: str, run_id: str) -> str:
    return f"{runs_dir(agent)}/{run_id}"


def source_path(agent: str, source: str, run_id: str, path: str) -> str:
    """The path in the source run folder of a file of this run folder.
    Refuses a path that is not in the folder of `run_id`: a record that
    keeps the paths of an agent folder with an old name, or a run.json
    edited by hand."""
    folder = run_dir(agent, run_id)
    if not path.startswith(f"{folder}/"):
        raise PathError(
            "name_conflict",
            f"Run {run_id} records {path} as a copied file, but the path is not in the folder "
            f"of the run, {folder}/. This can occur when the agent got a new name after the "
            "run. Start a new stage run.",
        )
    return run_dir(agent, source) + path[len(folder):]


def plain_path(path: str) -> str:
    """The one form in which a declared path is compared. `finish_stage`
    keeps a path as the model wrote it, so "<run>/./x" and "<run>//x" are
    "<run>/x". A ".." is refused when the path is declared, so this form is
    complete for every accepted path."""
    return str(PurePosixPath(path))


def _is_live(state: RunState) -> bool:
    return state.status in ("running", "pending")


def _own_finished(state: RunState, folder: str) -> StageState | None:
    for stage in state.stages:
        if stage.folder == folder and stage.status == "finished":
            return stage
    return None


def _copied(state: RunState, folder: str) -> CopiedStage | None:
    record = state.stage_run
    if record is None or not record.copy_done:
        return None
    for copied in record.copied:
        if copied.folder == folder:
            return copied
    return None


def holds(state: RunState, folder: str) -> bool:
    """True when the run ended and has the results of the stage `folder`: a
    finished stage of its own, or (a stage run) a copy that completed. A live
    run holds nothing; a script run holds nothing."""
    if _is_live(state) or state.kind == "script":
        return False
    return _copied(state, folder) is not None or _own_finished(state, folder) is not None


def made_at(state: RunState, folder: str) -> str | None:
    """When the stage finished where it was made, or None when not held."""
    if not holds(state, folder):
        return None
    copied = _copied(state, folder)
    if copied is not None:
        return copied.finished_at
    own = _own_finished(state, folder)
    return own.finished_at if own is not None else None


def results_of(state: RunState, folder: str) -> list[str] | None:
    """The paths that the stage `folder` declared, as paths of this run, or
    None when the run does not hold the stage."""
    if not holds(state, folder):
        return None
    copied = _copied(state, folder)
    if copied is not None:
        return list(copied.outputs)
    own = _own_finished(state, folder)
    return list(own.outputs) if own is not None else None


def stage_order(state: RunState) -> list[str]:
    """The stage folders the run knows: the copied ones, then its own."""
    copied = state.stage_run.copied if state.stage_run is not None else []
    return [c.folder for c in copied] + [s.folder for s in state.stages]


def made_files(state: RunState) -> set[str]:
    """The paths that the run made itself (declared by its own stages through
    `finish_stage`). A stage run made the files of its one stage, and only when
    that stage finished; a copy is not made."""
    if state.kind == "script":
        return set()
    if state.kind == "agent":
        return {path for stage in state.stages for path in stage.outputs}
    if state.stage_run is None:
        raise ValueError(f"Run {state.run_id} is a stage run with no stage_run record")
    own = _own_finished(state, state.stage_run.stage)
    return set(own.outputs) if own is not None else set()


def maker_of(state: RunState, path: str) -> str | None:
    """The stage that made `path`. A stage run: its stage. An agent run: the
    last stage that declared it, else the last finished stage (C13)."""
    if state.stage_run is not None:
        return state.stage_run.stage
    target = plain_path(path)
    for stage in reversed(state.stages):
        if any(plain_path(output) == target for output in stage.outputs):
            return stage.folder
    for stage in reversed(state.stages):
        if stage.status == "finished":
            return stage.folder
    return None


def declared_paths(state: RunState) -> set[str]:
    """Every path that a stage of the run declared, copied stages included."""
    copied = state.stage_run.copied if state.stage_run is not None else []
    return {p for s in state.stages for p in s.outputs} | {p for c in copied for p in c.outputs}


def stage_position(state: RunState, index: int) -> tuple[int, int]:
    """The 1-based position of a stage and the stage count (P10). A stage run
    reads both from its record; an agent run from its own stage list."""
    if state.stage_run is not None:
        return state.stage_run.position, state.stage_run.total
    return index + 1, len(state.stages)


def read_run_state(root: Path, agent: str, run_id: str) -> RunState | None:
    """The one reader of a run.json. None when the file is missing, is not
    a regular file, or does not validate — a run.json without `kind` too."""
    try:
        return RunState.model_validate_json(
            confined.read_text(root, f"{run_dir(agent, run_id)}/{RUN_STATE_FILE}")
        )
    except (
        ValidationError, UnicodeDecodeError, FileNotFoundError, NotADirectoryError,
        IsADirectoryError, PathError,
    ):
        return None
