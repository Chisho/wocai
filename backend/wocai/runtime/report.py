from __future__ import annotations

from wocai.models.types import Usage

_SUFFIX = {
    "failed": " (FAILED)",
    "cancelled": " (CANCELLED)",
    "interrupted": " (INTERRUPTED)",
    "finished": "",
}


def report_header(*, run_id: str, agent: str, model: dict[str, str], created_at: str) -> str:
    return (
        f"# Run Report — {agent} / {run_id}\n\n"
        f"Started: {created_at}\n"
        f"Model: {model.get('name', '?')} (configured as {model.get('label', '?')})\n"
    )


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
) -> str:
    """One `## Stage <nn> — <date>` section, in Req_Extractor's house style.

    Appended once per ATTEMPT, never rewritten: a resumed stage adds a second
    section rather than replacing the first, so the trail shows what actually
    happened rather than only how it ended (CR-002 deltas E and F).

    The closing line gives this attempt's own iterations and spend, then the
    stage's total so far, each labelled (BUG-033): a reader adding up the
    sections of a resumed stage must not count earlier attempts twice.
    """
    number = stage_folder.split("-", 1)[0]
    retry = f" — attempt {attempt}" if attempt > 1 else ""
    listed = ", ".join(path.rsplit("/", 1)[-1] for path in outputs) or "none"
    unknown = "" if usage_known else " (this provider does not report token usage)"
    return (
        f"## Stage {number} — {when}{_SUFFIX.get(status, '')}{retry}\n\n"
        f"{report.strip()}\n\n"
        f"outputs: {listed}; "
        f"this attempt: {_figures(attempt_iterations, attempt_usage, usage_known)}; "
        f"stage total: {_figures(total_iterations, total_usage, usage_known)}{unknown}\n"
    )


def _figures(iterations: int, usage: Usage, usage_known: bool) -> str:
    spend = (
        f"{usage.prompt_tokens} prompt / {usage.completion_tokens} completion tokens"
        if usage_known
        # Not "0": the provider never reported usage, and a report that prints
        # a confident zero is worse than one that admits the gap.
        else "spend unknown"
    )
    return f"{iterations} iterations, {spend}"


def log_line(when: str, kind: str, detail: str) -> str:
    """One event, one line.

    run.log is tailed, so an embedded newline would split a single event
    across two lines and make the trail unreadable exactly when someone is
    reading it to find out what went wrong.
    """
    flattened = " ".join(detail.split())
    return f"{when} [{kind}] {flattened}\n"
