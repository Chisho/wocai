from __future__ import annotations

import posixpath

from pydantic import BaseModel

from wocai.models.types import Message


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
    workspace_files: tuple[str, ...] = ()
    stage_scripts: tuple[str, ...] = ()


WORKING_AGREEMENT = """\
How this works:

- Everything you do happens through tools. Nothing else has any effect.
- Paths in tools are project-relative, exactly as written above.
- run_script sets the script's working directory to your run folder, so inside
  a script that folder is '.' and the project root is '../../../../'. A file
  you wrote at '{run_folder}/data.csv' is just 'data.csv' from the script's
  point of view; a wired input under 'files/' is '../../../../files/...'.
  Every path listed above shows both forms. run_script's args reach the
  script unchanged, so give a script the second form, never the tool path.
- You can write in your workspace and in your run folder. Your workspace
  persists between runs; the run folder is this run's record.
- Scripts attached to your stages are read-only. To change one for this run,
  copy it into your workspace and edit the copy.
- If a script crashes you get the traceback back. Read it, fix it, run it
  again. That is expected, not a failure.
- Failed attempts stay on disk on purpose. Do not clean them up.
- If something you need does not exist, do not invent it. Say what is missing
  and which earlier stage or agent would produce it.
- When the stage is done, call finish_stage with the files you produced and an
  honest account of what you did — including what went wrong on the way. That
  account becomes this stage's section of the run report, which a human reads.
- If you truly cannot continue, call fail_stage and say what you tried and what
  would let it succeed.\
"""


def _section(title: str, paths: tuple[str, ...], run_folder: str) -> str:
    """Each path twice: as the tool takes it (project-relative) and as a
    script sees it (relative to the run folder, its cwd). BUG-009: with only
    the first form, every live run handed a script the tool path and lost
    iterations to FileNotFoundError before guessing the '..' depth."""
    if not paths:
        return f"{title}:\n  (none)"
    listed = "\n".join(
        f"  {path}   (from a script: {posixpath.relpath(path, run_folder)})" for path in paths
    )
    return f"{title}:\n{listed}"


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
    attempt: int = 1,
    previous_reason: str | None = None,
) -> list[Message]:
    """The conversation a stage starts from.

    Takes no file content beyond `soul` and `rules`, which ARE the
    instructions rather than data to be processed. Everything else is a path
    the agent chooses to read — that is what keeps a large input from ending
    the stage before its first tool call.
    """
    index, total = position
    retry = ""
    if attempt > 1:
        # Cheap, and the alternative is an agent repeating the approach that
        # already failed (CR-002 delta E).
        retry = (
            f"\n\nThis is attempt {attempt} at this stage. The previous attempt "
            f"ended because: {previous_reason or 'no reason was recorded'}. "
            "The files it produced are still in the run folder — look at them "
            "before you start again.\n"
        )

    system = "\n\n".join(
        [
            f"You are {agent}, an agent in Wocai. This is who you are:",
            soul,
            f"You are running stage {index} of {total} of your workflow: {stage_folder}.",
            "These are this stage's rules. They are the job:",
            rules,
            f"Your run folder for this run is {run_folder}.",
            "What you can reach:",
            "\n".join(
                [
                    _section("Files wired into this run", manifest.inputs, run_folder),
                    _section("Outputs of upstream runs", manifest.upstream, run_folder),
                    _section(
                        "Produced by earlier stages of this run",
                        manifest.prior_outputs,
                        run_folder,
                    ),
                    _section("Already in this run's folder", manifest.run_files, run_folder),
                    _section("In your workspace", manifest.workspace_files, run_folder),
                    _section(
                        "Scripts attached to this stage", manifest.stage_scripts, run_folder
                    ),
                ]
            ),
            _deliverables(manifest.deliverables, run_folder),
            WORKING_AGREEMENT.format(run_folder=run_folder) + retry,
        ]
    )
    return [
        Message(role="system", content=system),
        Message(role="user", content=f"Run stage {stage_folder}."),
    ]
