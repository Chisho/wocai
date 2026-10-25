from __future__ import annotations

import posixpath

from pydantic import BaseModel

from wocai.models.types import Message
from wocai.store.runstate import EndedBy
from wocai.store.store import hidden_note


class Deliverable(BaseModel):
    """One entry of the agent's output template, as the agent sees it."""

    name: str
    description: str = ""


class Manifest(BaseModel):
    """What this stage can reach, as PATHS — and what the agent delivers.

    SPEC §5: "a manifest of input/upstream files and prior-stage outputs
    (paths, not inlined content)", plus the agent's declared deliverables
    (the output template's names and descriptions). The agent reads what it
    decides it needs with read_file, which is also what keeps a 200-page PDF
    from ending the stage before its first tool call.
    """

    deliverables: tuple[Deliverable, ...] = ()
    inputs: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()
    prior_outputs: tuple[str, ...] = ()
    run_files: tuple[str, ...] = ()
    run_files_cut: bool = False
    """True when `run_files` stopped at the listing cap: the section says so
    rather than passing a partial list off as the whole folder."""
    run_files_hidden: int = 0
    """Names each list leaves out because the app cannot use them (SPEC
    §12); its section says how many."""
    workspace_files: tuple[str, ...] = ()
    workspace_hidden: int = 0
    stage_scripts: tuple[str, ...] = ()
    stage_scripts_hidden: int = 0
    stage_run: bool = False
    """True in a stage run (Pass 8): only this stage runs, and the first user
    message says so."""
    prior_source: str | None = None
    """In a stage run, the run that `prior_outputs` were copied from; None
    for the first stage and in a full run."""


class PreviousAttempt(BaseModel):
    """How the attempt before this one ended: what a resumed stage is told
    (BUG-033). Without it each attempt started from an empty context, did
    not trust the files the last one left, and did the work again."""

    attempt: int
    ended_by: EndedBy | None
    """None when the backend stopped mid-attempt: nothing ended it."""
    reason: str | None


_ENDED = {
    "finish_stage": "the agent called finish_stage",
    "fail_stage": "the agent called fail_stage",
    "budget": "the stage's token budget ran out",
    "iterations": "the stage's iteration limit was reached",
    "model_error": "a model call failed",
    "internal_error": "Wocai hit an internal error",
    "infrastructure": "the script worker was not available",
    "cancelled": "the run was cancelled",
}


WORKING_AGREEMENT = """\
How this works:

- Everything you do happens through tools. Nothing else has any effect.
- Your run folder is named in the first user message. So are the files you
  can reach and the files you must deliver.
- Paths in tools are project-relative, exactly as written in the first user
  message.
- run_script sets the script's working directory to your run folder, so inside
  a script that folder is '.' and the project root is '../../../../'. A file
  you wrote at '<your run folder>/data.csv' is just 'data.csv' from the
  script's point of view; a wired input under 'files/' is
  '../../../../files/...'. Every path listed in the first user message shows
  both forms. run_script's args reach the script unchanged, so give a script the
  second form, never the tool path.
- You can write in your workspace and in your run folder. Your workspace
  persists between runs; the run folder is this run's record.
- Scripts attached to your stages are read-only. To change one for this run,
  copy it into your workspace and edit the copy.
- If a script crashes you get the traceback back. Read it, fix it, run it
  again. That is expected, not a failure.
- Failed attempts stay on disk on purpose. Do not clean them up.
- If something you need does not exist, do not invent it. Say what is missing
  and which earlier stage or agent would produce it.
- Call finish_stage as soon as everything under the rules' "Done when" is
  true. A check that passed is not run again, and work whose result is
  already on disk is not done again.
- When the stage is done, call finish_stage with the files you produced and an
  honest account of what you did — including what went wrong on the way. That
  account becomes this stage's section of the run report, which a human reads.
- If you truly cannot continue, call fail_stage and say what you tried and what
  would let it succeed.\
"""


def _section(title: str, paths: tuple[str, ...], run_folder: str, hidden: int = 0) -> str:
    """Each path twice: as the tool takes it (project-relative) and as a
    script sees it (relative to the run folder, its cwd). BUG-009: with only
    the first form, every live run handed a script the tool path and lost
    iterations to FileNotFoundError before guessing the '..' depth. A last
    line counts the names the list leaves out (SPEC §12)."""
    lines = [
        f"  {path}   (from a script: {posixpath.relpath(path, run_folder)})" for path in paths
    ]
    if hidden:
        lines.append(f"  ({hidden_note(hidden)})")
    listed = "\n".join(lines) or "  (none)"
    return f"{title}:\n{listed}"


def _run_files(paths: tuple[str, ...], cut: bool, hidden: int, run_folder: str) -> str:
    listed = _section("Already in this run's folder", paths, run_folder, hidden)
    if not cut:
        return listed
    return (
        f"{listed}\n  (the list stops here; there is more in the folder, "
        "and list_files shows it)"
    )


def _resume(previous: PreviousAttempt, run_folder: str) -> str:
    """The facts a resumed stage starts from, and what to do with them."""
    how = _ENDED[previous.ended_by] if previous.ended_by else "the backend stopped during it"
    return (
        f"This is attempt {previous.attempt + 1} at this stage. Attempt "
        f"{previous.attempt} ended because {how} "
        f"(ended_by: {previous.ended_by or 'none, interrupted'}). Its message: "
        f"{previous.reason or 'none was recorded'}\n"
        "Every file the earlier attempts wrote is still on disk: the run folder "
        "list above and your workspace show them, and this stage's sections in "
        f"{run_folder}/run-report.md say what each attempt did. Check what already "
        "exists before you do any work again. Keep a result that is there and "
        "correct, and continue from where the last attempt stopped. If the "
        "rules' \"Done when\" is already met, confirm it once and call finish_stage."
    )


_STAGE_RUN = (
    "This is a stage run: only this stage runs, and the later stages do not run in this run."
)


def _stage_run(source: str | None) -> str:
    """The line that tells a stage that it runs alone (Pass 8)."""
    if source is None:
        return f"{_STAGE_RUN} This is the first stage, so there are no earlier results."
    return (
        f"{_STAGE_RUN} The results of the earlier stages were copied from run {source} "
        "into your run folder."
    )


def _deliverables(deliverables: tuple[Deliverable, ...], run_folder: str) -> str:
    """The output template, as the files the run folder must end up holding.
    An Output shows the file of that name in the run's folder, so the name
    is the contract."""
    title = "What you deliver (your output template)"
    if not deliverables:
        return f"{title}:\n  (none declared)"
    listed = "\n".join(
        f"  {run_folder}/{item.name}" + (f" — {item.description}" if item.description else "")
        for item in deliverables
    )
    return (
        f"{title}:\n{listed}\n"
        "  Write each one at exactly that path, by the stage whose rules produce it, "
        "and name it in that stage's finish_stage."
    )


def build_stage_context(
    *,
    soul: str,
    rules: str,
    agent: str,
    stage_folder: str,
    position: tuple[int, int],
    run_folder: str,
    manifest: Manifest,
    previous: PreviousAttempt | None = None,
) -> list[Message]:
    """The conversation a stage starts from: a system message and a first
    user message.

    Takes no file content beyond `soul` and `rules`, which ARE the
    instructions rather than data to be processed. Everything else is a path
    the agent chooses to read — that is what keeps a large input from ending
    the stage before its first tool call.

    The system message is fixed text for a given agent and stage: no run
    folder, run id, date or resume fact. The provider's prompt cache hits only
    on an identical prefix, so every fact that changes per run goes in the
    first user message (Phase 8D R1): the run folder, the manifest, the
    deliverables and, on a resumed stage, the resume facts. The resume facts
    come last, as the thing to act on first (CR-002 delta E, BUG-033). A
    stage run (Pass 8) is said in the first user message only, after the
    run folder: the system message of stage 20 run alone is the system
    message of stage 20 in a full run.

    The system message goes from the most shared text to the least shared:
    the working agreement (the same for every agent and stage), then the
    identity line and the soul (the same for every run of the agent), then
    the stage position and the rules. So all agents share one cache prefix.
    """
    index, total = position

    system = "\n\n".join(
        [
            WORKING_AGREEMENT,
            f"You are {agent}, an agent in Wocai. This is who you are:",
            soul,
            f"You are running stage {index} of {total} of your workflow: {stage_folder}.",
            "These are this stage's rules. They are the job:",
            rules,
        ]
    )
    user = "\n\n".join(
        [
            f"Run stage {stage_folder}.",
            f"Your run folder for this run is {run_folder}.",
            *([_stage_run(manifest.prior_source)] if manifest.stage_run else []),
            "What you can reach:",
            "\n".join(
                [
                    _section("Files wired into this run", manifest.inputs, run_folder),
                    _section("Outputs of upstream runs", manifest.upstream, run_folder),
                    _section(
                        f"Produced by earlier stages (copied from run {manifest.prior_source})"
                        if manifest.prior_source is not None
                        else "Produced by earlier stages of this run",
                        manifest.prior_outputs,
                        run_folder,
                    ),
                    _run_files(
                        manifest.run_files,
                        manifest.run_files_cut,
                        manifest.run_files_hidden,
                        run_folder,
                    ),
                    _section(
                        "In your workspace",
                        manifest.workspace_files,
                        run_folder,
                        manifest.workspace_hidden,
                    ),
                    _section(
                        "Scripts attached to this stage",
                        manifest.stage_scripts,
                        run_folder,
                        manifest.stage_scripts_hidden,
                    ),
                ]
            ),
            _deliverables(manifest.deliverables, run_folder),
            *([_resume(previous, run_folder)] if previous is not None else []),
        ]
    )
    return [
        Message(role="system", content=system),
        Message(role="user", content=user),
    ]
