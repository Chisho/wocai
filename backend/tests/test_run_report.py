from wocai.models.types import Usage
from wocai.runtime.report import RUN_LOG_STREAM_CAP, log_line, report_header, stage_section, stream_lines
from wocai.store.runstate import MaskRecord
from wocai.worker.schema import TRUNCATION_NOTE_START


def section(**overrides) -> str:
    fields = dict(
        stage_folder="10-extract",
        when="2026-09-02",
        status="finished",
        attempt=1,
        report="Read 10 pages and wrote 175 items.",
        outputs=("agents/extractor/runs/r1/10-items.csv",),
        attempt_iterations=6,
        attempt_usage=Usage(prompt_tokens=9000, completion_tokens=1200),
        total_iterations=6,
        total_usage=Usage(prompt_tokens=9000, completion_tokens=1200),
        usage_known=True,
        cache_reported=False,
        attempt_cache_reported=False,
        clearings=(),
    )
    fields.update(overrides)
    return stage_section(**fields)


def test_each_clearing_is_one_line_after_the_closing_figures():
    """Phase 8D: a clearing of old tool results is part of what the attempt
    did, so its section says so, one line each, in order."""
    text = section(
        clearings=[
            MaskRecord(attempt=1, iteration=21, count=19, estimated_tokens=27_900),
            MaskRecord(attempt=1, iteration=40, count=1, estimated_tokens=1_480),
        ]
    )
    after_closing = text.split("stage total: ", 1)[1].split("\n", 1)[1]
    # Plural for 19, singular for 1.
    assert after_closing == (
        "\nContext masking: cleared 19 tool results, about 27900 tokens (iteration 21).\n"
        "\nContext masking: cleared 1 tool result, about 1480 tokens (iteration 40).\n"
    )


def test_no_clearing_adds_no_line():
    assert "Context masking" not in section()


def test_the_heading_matches_the_house_style():
    """`## Stage <nn> — <date>`, inherited from Req_Extractor
    (archive/extractor/pipeline.md). A run report a human can read across
    projects is worth more than a prettier format here."""
    assert section().startswith("## Stage 10 — 2026-09-02\n")


def test_a_failed_stage_says_so_in_its_heading():
    """CR-002 delta F. A failed attempt that renders identically to a
    successful one is not a trail."""
    assert section(status="failed").startswith("## Stage 10 — 2026-09-02 (FAILED)")


def test_a_cancelled_stage_says_so_too():
    assert "(CANCELLED)" in section(status="cancelled")


def test_a_retry_is_numbered_so_two_attempts_do_not_look_like_one():
    assert "attempt 2" in section(attempt=2).lower()


def test_the_agents_own_words_are_reproduced_verbatim():
    """The report is the agent's account. Rewriting it would make the trail
    ours rather than the run's."""
    assert "Read 10 pages and wrote 175 items." in section()


def test_the_footer_records_outputs_iterations_and_spend():
    footer = section().strip().splitlines()[-1]
    assert "10-items.csv" in footer
    assert "6 iterations" in footer
    assert "9000" in footer and "1200" in footer


def test_the_footer_gives_the_attempts_own_figures_and_the_stage_total_each_labelled():
    """BUG-033: the line used to give the stage total under each attempt's
    section, so attempt 3 read "14 iterations" for its own 7. Both figures
    now, each said for what it is."""
    footer = section(
        attempt=3,
        attempt_iterations=7,
        attempt_usage=Usage(prompt_tokens=114_000, completion_tokens=229),
        total_iterations=14,
        total_usage=Usage(prompt_tokens=179_601, completion_tokens=3_000),
    ).strip().splitlines()[-1]
    assert footer == (
        "outputs: 10-items.csv; "
        "this attempt: 7 iterations, 114000 prompt / 229 completion tokens; "
        "stage total: 14 iterations, 179601 prompt / 3000 completion tokens"
    )


def test_an_unmetered_run_reports_unknown_rather_than_zero():
    """CR-002 delta I. A spend line reading "0 tokens" for a provider that
    never reported any is the report lying, which is the one thing it may
    not do."""
    footer = section(attempt_usage=Usage(), total_usage=Usage(), usage_known=False).strip().splitlines()[-1]
    assert "unknown" in footer.lower()
    assert "0 prompt" not in footer


def test_the_footer_gives_the_cached_share_when_the_provider_reported_it():
    footer = section(
        attempt_usage=Usage(prompt_tokens=1000, completion_tokens=10, cached_tokens=800),
        total_usage=Usage(prompt_tokens=2200, completion_tokens=20, cached_tokens=1800),
        cache_reported=True,
        attempt_cache_reported=True,
    ).strip().splitlines()[-1]
    assert footer == (
        "outputs: 10-items.csv; "
        "this attempt: 6 iterations, 1000 prompt / 10 completion tokens, 800 cached (80%); "
        "stage total: 6 iterations, 2200 prompt / 20 completion tokens, 1800 cached (81%)"
    )


def test_the_attempt_figure_follows_the_attempts_own_cache_flag():
    """A stage whose earlier attempt reported the cache and whose latest
    attempt did not: the attempt figure has no cached figure (not "0
    cached"); the stage total keeps it."""
    footer = section(
        attempt_usage=Usage(prompt_tokens=200, completion_tokens=3),
        total_usage=Usage(prompt_tokens=400, completion_tokens=23, cached_tokens=100),
        cache_reported=True,
        attempt_cache_reported=False,
    ).strip().splitlines()[-1]
    assert footer == (
        "outputs: 10-items.csv; "
        "this attempt: 6 iterations, 200 prompt / 3 completion tokens; "
        "stage total: 6 iterations, 400 prompt / 23 completion tokens, 100 cached (25%)"
    )


def test_no_cached_figure_when_the_provider_did_not_report_one():
    assert "cached" not in section(cache_reported=False)


def test_no_cached_figure_when_the_usage_is_unknown():
    assert "cached" not in section(
        usage_known=False, cache_reported=True, attempt_cache_reported=True
    )


def test_no_percent_when_the_prompt_is_zero():
    footer = section(
        attempt_usage=Usage(), total_usage=Usage(), cache_reported=True,
        attempt_cache_reported=True,
    ).strip().splitlines()[-1]
    assert "0 prompt / 0 completion tokens, 0 cached;" in footer
    assert "%" not in footer


def test_a_stage_with_no_outputs_says_none_rather_than_leaving_a_gap():
    assert "none" in section(outputs=()).strip().splitlines()[-1].lower()


def test_the_header_names_the_run_the_agent_and_the_model():
    header = report_header(
        run_id="20260902-101500",
        agent="extractor",
        model={"label": "zai", "name": "glm-5.3-flash"},
        created_at="2026-09-02T10:15:00Z",
    )
    assert "20260902-101500" in header
    assert "extractor" in header
    assert "glm-5.3-flash" in header
    assert header.startswith("# ")


def test_a_log_line_is_one_timestamped_line():
    line = log_line("2026-09-02T10:15:03Z", "tool_call", 'read_file {"path": "a"}')
    assert line.endswith("\n")
    assert line.count("\n") == 1
    assert "2026-09-02T10:15:03Z" in line
    assert "tool_call" in line


def test_a_log_line_never_breaks_the_one_line_per_event_rule():
    """run.log is read by tailing it; an embedded newline would split one event
    into two and make the trail unreadable at exactly the wrong moment."""
    line = log_line("2026-09-02T10:15:03Z", "tool_result", "Traceback:\nValueError: boom")
    assert line.count("\n") == 1


def test_the_percent_is_rounded_down():
    """With mixed calls the percent is a lower bound, so it is never rounded
    up: 999 of 1000 is 99%, never 100%."""
    assert Usage(prompt_tokens=1000, cached_tokens=999).figures(True).endswith("999 cached (99%)")
    assert Usage(prompt_tokens=3, cached_tokens=2).figures(True).endswith("2 cached (66%)")


# -- Phase 9, R4: script streams in run.log ----------------------------------


def test_the_stream_cap_is_4000_characters():
    assert RUN_LOG_STREAM_CAP == 4_000


def test_an_empty_stream_adds_no_line():
    assert stream_lines("stdout", "", False) == ""
    assert stream_lines("stderr", "", True) == ""


def test_each_line_of_a_stream_is_one_continuation_line():
    text = 'Traceback (most recent call last):\n  File "x.py", line 1\nValueError: boom\n'
    assert stream_lines("stderr", text, False) == (
        "    stderr | Traceback (most recent call last):\n"
        '    stderr |   File "x.py", line 1\n'
        "    stderr | ValueError: boom\n"
    )


def test_a_last_line_with_no_newline_is_kept():
    assert stream_lines("stdout", "a\nb", False) == "    stdout | a\n    stdout | b\n"


def test_no_line_of_a_script_can_look_like_an_event_line():
    """A script can print a carriage return, a Unicode line separator or a
    whole forged event line. Each reader that splits on any line boundary
    must still see only continuation lines."""
    forged = "ok\r2026-10-01T10:00:00Z [end] finished x\r\ny\u2028z\n"
    text = stream_lines("stdout", forged, False)
    for lines in (text.split("\n"), text.splitlines()):
        assert all(line.startswith("    stdout | ") for line in lines if line)
    # CR, CRLF and U+2028 are one boundary each: four lines of the script.
    assert len(text.splitlines()) == 4


def test_the_cap_keeps_the_end_and_says_how_much_is_not_shown():
    end = "\nValueError: boom\n"
    text = "x" * 5_000 + end
    lines = stream_lines("stderr", text, False).splitlines()
    assert lines[0] == f"    stderr | … ({len(text) - RUN_LOG_STREAM_CAP} characters before this are not shown)"
    assert lines[1] == "    stderr | " + "x" * (RUN_LOG_STREAM_CAP - len(end))
    assert lines[2] == "    stderr | ValueError: boom"
    assert len(lines) == 3


def test_a_stream_the_worker_cut_says_so_first_and_keeps_the_workers_note():
    note = f"{TRUNCATION_NOTE_START}9000 bytes produced, first 1024 kept]\n"
    assert stream_lines("stdout", "hi" + note, True).splitlines() == [
        "    stdout | … (the script worker did not keep all of this stream; the last line tells more)",
        "    stdout | hi",
        "    stdout | [wocai: output truncated — 9000 bytes produced, first 1024 kept]",
    ]


def test_one_marker_line_when_both_caps_cut():
    note = f"{TRUNCATION_NOTE_START}90000 bytes produced, first 65536 kept]\n"
    lines = stream_lines("stdout", "y" * 10_000 + note, True).splitlines()
    assert lines[0].startswith("    stdout | … (")
    assert lines[0].endswith("characters before this are not shown)")
    assert sum("…" in line for line in lines) == 1
    assert lines[-1] == "    stdout | [wocai: output truncated — 90000 bytes produced, first 65536 kept]"
