from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from wocai.models.types import Usage
from wocai.runtime.masking import describe
from wocai.store.runstate import (
    CompactionRecord,
    MaskRecord,
    StageRunRecord,
    compaction_failure_words,
)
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


def report_header(
    *,
    run_id: str,
    agent: str,
    model: dict[str, str],
    created_at: str,
    warnings: Sequence[str] = (),
) -> str:
    """The first lines of an agent run's report. `warnings` are the lines of
    the stale upstream Outputs (Pass 8, C12), one `Warning:` line each."""
    return (
        f"# Run Report — {agent} / {run_id}\n\n"
        f"Started: {created_at}\n"
        f"Model: {model.get('name', '?')} (configured as {model.get('label', '?')})\n"
        + _warning_lines(warnings)
    )


def stage_run_header(
    *,
    run_id: str,
    agent: str,
    model: dict[str, str],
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
        f"Agent: {agent}. Model: {model.get('label', '?')} ({model.get('name', '?')}). "
        f"Started: {created_at}.",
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
    attempt_iterations: int,
    attempt_usage: Usage,
    total_iterations: int,
    total_usage: Usage,
    usage_known: bool,
    cache_reported: bool,
    attempt_cache_reported: bool,
    clearings: Sequence[MaskRecord],
    compactions: Sequence[CompactionRecord],
) -> str:
    """One `## Stage <nn> — <date>` section, in Req_Extractor's house style.

    Appended once per ATTEMPT, never rewritten: a resumed stage adds a second
    section rather than replacing the first, so the trail shows what actually
    happened rather than only how it ended (CR-002 deltas E and F).

    The closing line gives this attempt's own iterations and spend, then the
    stage's total so far, each labelled (BUG-033): a reader adding up the
    sections of a resumed stage must not count earlier attempts twice.
    When the provider reported cached tokens, each figure also gives the
    cached share of the prompt (Phase 8D): the attempt figure when a call of
    this attempt reported them (`attempt_cache_reported`), the stage total
    when a call of any attempt did (`cache_reported`). Then one line for each clearing
    of old tool results in this attempt (`clearings`, Phase 8D), and after
    them one line for each compaction of this attempt (`compactions`, Pass
    7). The summary text is never in the report: it is in run.log.
    """
    number = stage_folder.split("-", 1)[0]
    retry = f" — attempt {attempt}" if attempt > 1 else ""
    listed = ", ".join(path.rsplit("/", 1)[-1] for path in outputs) or "none"
    unknown = "" if usage_known else " (this provider does not report token usage)"
    return (
        f"## Stage {number} — {when}{_SUFFIX.get(status, '')}{retry}\n\n"
        f"{report.strip()}\n\n"
        f"outputs: {listed}; "
        f"this attempt: {_figures(attempt_iterations, attempt_usage, usage_known, attempt_cache_reported)}; "
        f"stage total: {_figures(total_iterations, total_usage, usage_known, cache_reported)}{unknown}\n"
        + "".join(
            f"\nContext masking: {describe(record.count, record.estimated_tokens)} "
            f"(iteration {record.iteration}).\n"
            for record in clearings
        )
        + "".join("\n" + compaction_report_line(record) + "\n" for record in compactions)
    )


def compaction_report_line(record: CompactionRecord) -> str:
    """The report line of one compaction (Pass 7). A done one gives the
    messages it replaced, the summary's size and the spend of the summary
    call ("spend unknown" when the provider reported none). A failed one
    gives the failure in words and what the stage did then: on the proactive
    path (`estimate`) the stage continued; on the reactive path (`provider`)
    a failed summary ended the stage."""
    if record.outcome == "failed":
        words = compaction_failure_words(record.failure or "")
        then = (
            "The stage ended."
            if record.trigger == "provider"
            else "The stage continued without it."
        )
        return f"Context compaction failed at iteration {record.iteration}: {words}. {then}"
    spend = (
        record.usage.figures(record.cache_reported) if record.usage_reported else "spend unknown"
    )
    return (
        f"Context compaction: {record.messages} messages replaced by a summary of about "
        f"{record.summary_tokens} tokens (iteration {record.iteration}; the summary call: "
        f"{spend})."
    )


def _figures(iterations: int, usage: Usage, usage_known: bool, cache_reported: bool) -> str:
    spend = (
        usage.figures(cache_reported)
        if usage_known
        # Not "0": the provider never reported usage, and a report that prints
        # a confident zero is worse than one that admits the gap.
        else "spend unknown"
    )
    return f"{iterations} iterations, {spend}"


def script_header(*, run_id: str, agent: str, path: str, created_at: str) -> str:
    """The first lines of a script run's report (Phase 8C)."""
    return f"# Script run {run_id} — {agent}\n\n- Script: {path}\n- Started: {created_at}\n"


_ENDED = {
    "exit": "the script exited",
    "timeout": "the time limit stopped it",
    "killed": "a process the script started was still running and was killed",
    "cancelled": "cancelled by the user",
    "infrastructure": "the script worker gave no usable answer",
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

_CUT_BY_WORKER = (
    "… (the script worker did not keep all of this stream; the last line tells more)"
)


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
    characters that are not shown. When only the worker's cap cut the
    stream (`truncated`), the first line says so; the worker's own note is
    then the last line.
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
        head.append(_CUT_BY_WORKER)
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
