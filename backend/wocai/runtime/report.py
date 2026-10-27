from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from wocai.copilot.stage import ended_words, limit_text
from wocai.store.runstate import EndedBy, StageRunRecord
from wocai.store.sizes import files_text, size_text
from wocai.store.store import hidden_note

_SUFFIX = {
    "failed": " (FAILED)",
    "cancelled": " (CANCELLED)",
    "interrupted": " (INTERRUPTED)",
    "finished": "",
}


COPIED_SHOWN = 50
"""The copied paths that the header of a stage run names; then it says how
many more there are."""


def _model_text(model: str | None) -> str:
    return model or "the default of Copilot"


def report_header(
    *,
    run_id: str,
    agent: str,
    model: str | None,
    created_at: str,
    warnings: Sequence[str] = (),
) -> str:
    """The first lines of an agent run's report. `model` is the Copilot model
    of the first stage. `warnings` are the lines of the stale upstream
    Outputs (Pass 8, C12), one `Warning:` line each."""
    return (
        f"# Run Report — {agent} / {run_id}\n\n"
        f"Started: {created_at}\n"
        f"Copilot model: {_model_text(model)}\n"
        + _warning_lines(warnings)
    )


def stage_run_header(
    *,
    run_id: str,
    agent: str,
    model: str | None,
    created_at: str,
    record: StageRunRecord,
    sources: Mapping[str, str],
    sizes_total: int,
    warnings: Sequence[str],
) -> str:
    """The first lines of a stage run's report (Pass 8, design §4): the one
    stage that runs, the source run, what each earlier stage gives and from
    which run, and the files to copy. `sources` maps each path of this run
    folder to its path in the source run folder, in the order of the copy;
    `sizes_total` is their size in bytes. The record's warnings come first,
    then `warnings`, the lines of the stale upstream Outputs.

    It is written before the copy. When the copy does not end, a line under
    it says so."""
    lines = [
        f"# Stage run {run_id}",
        "",
        f"Agent: {agent}. Copilot model: {_model_text(model)}. Started: {created_at}.",
        f"Stage: {record.stage} ({record.position} of {record.total}). Only this stage runs. "
        "The later stages do not run.",
    ]
    if record.source is None:
        lines.append("No earlier stage: no source run. Only the wired inputs.")
    else:
        last = record.copied[-1].folder
        lines.append(f"Source run: {record.source}, the newest run in which {last} finished.")
        lines += [
            f"  {stage.folder}: made in run {stage.made_in}; {files_text(len(stage.outputs))} "
            "copied."
            for stage in record.copied
        ]
        listed = list(sources.items())
        if listed:
            lines.append(
                f"Copied into this folder ({files_text(len(listed))}, {size_text(sizes_total)}):"
            )
        else:
            lines.append("Copied into this folder: no files.")
        lines += [f"  {target} (from {source})" for target, source in listed[:COPIED_SHOWN]]
        if len(listed) > COPIED_SHOWN:
            lines.append(f"  … and {len(listed) - COPIED_SHOWN} more")
    return "\n".join(lines) + "\n" + _warning_lines([*record.warnings, *warnings])


def _warning_lines(warnings: Sequence[str]) -> str:
    return "".join(f"Warning: {line}\n" for line in warnings)


def stage_section(
    *,
    stage_folder: str,
    when: str,
    status: str,
    attempt: int,
    report: str,
    outputs: tuple[str, ...] | list[str],
    ended_by: EndedBy | None,
    duration_s: int | None,
    time_limit_s: int | None,
    session_file: str | None,
) -> str:
    """One `## Stage <nn> — <date>` section, in Req_Extractor's house style.

    Appended once per ATTEMPT, never rewritten: a resumed stage adds a second
    section rather than replacing the first, so the trail shows what actually
    happened rather than only how it ended (CR-002 deltas E and F).

    The closing line gives the outputs, how the attempt ended, and its time
    with the time limit (copilot-local design §8.2). A value the attempt did
    not get is said to be missing, never shown as a zero. Then the Copilot
    session file of the attempt, when there is one: the full trail.
    """
    number = stage_folder.split("-", 1)[0]
    retry = f" — attempt {attempt}" if attempt > 1 else ""
    listed = ", ".join(path.rsplit("/", 1)[-1] for path in outputs) or "none"
    ended = ended_words(ended_by) if ended_by else "the backend stopped during this attempt"
    time = "not measured" if duration_s is None else _duration(duration_s)
    limit = "" if time_limit_s is None else f" (limit {limit_text(time_limit_s)})"
    session = f"\nCopilot session: {session_file}\n" if session_file else ""
    return (
        f"## Stage {number} — {when}{_SUFFIX.get(status, '')}{retry}\n\n"
        f"{report.strip()}\n\n"
        f"outputs: {listed}; ended: {ended}; time: {time}{limit}\n"
        + session
    )


def _duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} s"
    return f"{seconds // 60} min {seconds % 60} s"


def script_header(*, run_id: str, agent: str, path: str, created_at: str) -> str:
    """The first lines of a script run's report (Phase 8C)."""
    return f"# Script run {run_id} — {agent}\n\n- Script: {path}\n- Started: {created_at}\n"


_ENDED = {
    "exit": "the script exited",
    "timeout": "the time limit stopped it",
    "killed": "the script exited, and Wocai killed a process it started that was still running",
    "cancelled": "cancelled by the user",
    "infrastructure": "the script did not start",
}


def script_section(
    *,
    when: str,
    command: str,
    exit_code: int | None,
    ended: str | None,
    duration_s: float | None,
    made: list[str],
    made_truncated: bool,
    made_hidden: int,
) -> str:
    """The one `## Script — <date>` section of a script run: what ran and
    how it ended, one bullet each. A value the run did not get is said to
    be missing, never shown as a zero."""
    exit_text = "no exit code" if exit_code is None else f"exit code {exit_code}"
    duration = "not measured" if duration_s is None else f"{duration_s:.1f} s"
    listed = ", ".join(made) or "none"
    if made_truncated:
        listed += " and more"
    if made_hidden:
        listed += f" ({hidden_note(made_hidden)})"
    return (
        f"## Script — {when}\n\n"
        f"- Command: `{command}`\n"
        f"- Exit: {exit_text}\n"
        f"- Ended: {_ENDED.get(ended or '', 'not recorded')}\n"
        f"- Duration: {duration}\n"
        f"- Made: {listed}\n"
    )


def log_line(when: str, kind: str, detail: str) -> str:
    """One event, one line.

    run.log is tailed, so an embedded newline would split a single event
    across two lines and make the trail unreadable exactly when someone is
    reading it to find out what went wrong.
    """
    flattened = " ".join(detail.split())
    return f"{when} [{kind}] {flattened}\n"


RUN_LOG_STREAM_CAP = 4_000
"""The characters of each script stream that run.log keeps (Phase 9, R4):
the end of the stream, where a traceback ends. This cap does not change the
tool result or a script run's stdout.txt and stderr.txt."""

_CUT_BY_CAP = "… (the output cap did not keep all of this stream; the last line tells more)"


def stream_lines(stream: Literal["stdout", "stderr"], text: str, truncated: bool) -> str:
    """The continuation lines of one script stream in run.log (Phase 9, R4).

    The format that the Console reads: an event line is
    `<ISO time> [<kind>] <detail>` (`log_line`); a line that starts with
    four spaces and `stdout | ` or `stderr | ` continues the event above it.

    `text` must be redacted already. This function cuts, and a key is
    redacted whole before any cut. Empty text gives "". Else the last
    RUN_LOG_STREAM_CAP characters, one line for each line of the stream.
    `str.splitlines` breaks on every line boundary that a reader can use
    (CR, LF, CRLF, U+2028 and the others), so no line of a script can start
    a line of run.log that looks like an event.

    When this cap cut the start, the first line gives the number of
    characters that are not shown. When only the output cap cut the
    stream (`truncated`), the first line says so; the executor's own note
    is then the last line.
    """
    if not text:
        return ""
    prefix = f"    {stream} | "
    shown = text[-RUN_LOG_STREAM_CAP:]
    hidden = len(text) - len(shown)
    head: list[str] = []
    if hidden:
        head.append(f"… ({hidden} characters before this are not shown)")
    elif truncated:
        head.append(_CUT_BY_CAP)
    return "".join(f"{prefix}{line}\n" for line in [*head, *shown.splitlines()])


SUMMARY_LOG_CAP = 16_000
"""The characters of a compaction summary that run.log keeps (Pass 7): the
start, where the task state is."""


def summary_lines(text: str | None) -> str:
    """The continuation lines of a compaction summary in run.log (Pass 7),
    under its `[compact]` line: `    summary | ` before each line.

    `text` must be redacted already. Empty or None gives "". Else the first
    SUMMARY_LOG_CAP characters, one line for each line of the summary.
    `str.splitlines` breaks on every line boundary that a reader can use
    (CR, LF, CRLF, U+2028 and the others), so no line of a summary can start
    a line of run.log that looks like an event. When this cap cut the end, a
    last line gives the number of characters that are not shown.
    """
    if not text:
        return ""
    prefix = "    summary | "
    shown = text[:SUMMARY_LOG_CAP]
    lines = shown.splitlines()
    hidden = len(text) - len(shown)
    if hidden:
        lines.append(f"… ({hidden} characters after this are not shown)")
    return "".join(f"{prefix}{line}\n" for line in lines)
