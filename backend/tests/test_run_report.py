from wocai.models.types import Usage
from wocai.runtime.report import (
    RUN_LOG_STREAM_CAP,
    SUMMARY_LOG_CAP,
    compaction_report_line,
    log_line,
    report_header,
    stage_run_header,
    stage_section,
    stream_lines,
    summary_lines,
)
from wocai.store.runstate import (
    CompactionRecord,
    CopiedStage,
    MaskRecord,
    StageCompaction,
    StageRunRecord,
)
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
        compactions=(),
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


# -- Pass 7: context compaction ------------------------------------------------


def compaction(**overrides) -> StageCompaction:
    fields = dict(
        attempt=1,
        iteration=37,
        trigger="estimate",
        messages=42,
        span_tokens=30_000,
        summary_tokens=1_800,
        usage=Usage(prompt_tokens=41_000, completion_tokens=1_900),
        usage_reported=True,
        cache_reported=False,
        outcome="done",
        failure=None,
    )
    fields.update(overrides)
    return StageCompaction(**fields)


def test_each_compaction_is_one_line_after_the_masking_lines():
    text = section(
        clearings=[MaskRecord(attempt=1, iteration=21, count=19, estimated_tokens=27_900)],
        compactions=[
            compaction(),
            compaction(
                iteration=40, messages=8, summary_tokens=900, cache_reported=True,
                usage=Usage(prompt_tokens=2_000, completion_tokens=100, cached_tokens=500),
            ),
            compaction(iteration=41, usage=Usage(), usage_reported=False),
        ],
    )
    after_closing = text.split("stage total: ", 1)[1].split("\n", 1)[1]
    assert after_closing == (
        "\nContext masking: cleared 19 tool results, about 27900 tokens (iteration 21).\n"
        "\nContext compaction: 42 messages replaced by a summary of about 1800 tokens "
        "(iteration 37; the summary call: 41000 prompt / 1900 completion tokens).\n"
        "\nContext compaction: 8 messages replaced by a summary of about 900 tokens "
        "(iteration 40; the summary call: 2000 prompt / 100 completion tokens, 500 cached (25%)).\n"
        "\nContext compaction: 42 messages replaced by a summary of about 1800 tokens "
        "(iteration 41; the summary call: spend unknown).\n"
    )


def test_no_compaction_adds_no_line():
    assert "Context compaction" not in section()


def test_a_failed_estimate_compaction_says_the_stage_continued():
    record = compaction(outcome="failed", failure="cut", summary_tokens=0)
    assert compaction_report_line(record) == (
        "Context compaction failed at iteration 37: the summary was cut at the output limit. "
        "The stage continued without it."
    )
    failed = compaction(
        outcome="failed", failure="model_error:rate_limited", usage=Usage(), usage_reported=False
    )
    assert compaction_report_line(failed) == (
        "Context compaction failed at iteration 37: the summary call failed (rate_limited). "
        "The stage continued without it."
    )


def test_a_failed_provider_compaction_says_the_stage_ended():
    record = CompactionRecord(
        iteration=3, trigger="provider", messages=4, span_tokens=3_000, summary_tokens=0,
        outcome="failed", failure="empty",
    )
    assert compaction_report_line(record) == (
        "Context compaction failed at iteration 3: the summary was empty. The stage ended."
    )


def test_the_summary_log_cap_is_16000_characters():
    assert SUMMARY_LOG_CAP == 16_000


def test_an_empty_summary_adds_no_line():
    assert summary_lines(None) == ""
    assert summary_lines("") == ""


def test_each_line_of_a_summary_is_one_continuation_line():
    assert summary_lines("## Task state\nTen files were read.") == (
        "    summary | ## Task state\n"
        "    summary | Ten files were read.\n"
    )


def test_a_summary_line_can_never_start_an_event_line():
    """Review Focus 5: model text in the summary can quote a run.log event
    line, a carriage return or a Unicode line separator. Each reader that
    splits on any line boundary sees only continuation lines."""
    text = "ok\n2026-10-18T00:00:00Z [end] stage finished x\r\ny"
    lines = summary_lines(text)
    assert all(line.startswith("    summary | ") for line in lines.splitlines())
    assert all(line.startswith("    summary | ") for line in lines.split("\n") if line)
    # LF, U+2028 and CRLF are one boundary each: four lines of the summary.
    assert len(lines.splitlines()) == 4


def test_the_summary_lines_keep_the_first_16000_characters_with_a_cut_note():
    text = "a" * 10 + "\n" + "b" * 20_000
    lines = summary_lines(text).splitlines()
    assert lines == [
        "    summary | " + "a" * 10,
        "    summary | " + "b" * (SUMMARY_LOG_CAP - 11),
        f"    summary | … ({len(text) - SUMMARY_LOG_CAP} characters after this are not shown)",
    ]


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


def test_a_full_run_header_gives_each_warning_after_the_model_line():
    header = report_header(
        run_id="r1",
        agent="b",
        model={"label": "zai", "name": "glm-5.3-flash"},
        created_at="2026-10-25T10:00:00Z",
        warnings=["Upstream Output report.md of agent a is stale: x", "second"],
    )
    assert header == (
        "# Run Report — b / r1\n\n"
        "Started: 2026-10-25T10:00:00Z\n"
        "Model: glm-5.3-flash (configured as zai)\n"
        "Warning: Upstream Output report.md of agent a is stale: x\n"
        "Warning: second\n"
    )


MODEL = {"label": "zai", "name": "glm-5.3-flash"}
T_DIR = "agents/a/runs/T"
S_DIR = "agents/a/runs/S"


def test_the_stage_run_header_is_exact():
    record = StageRunRecord(
        stage="30-report",
        position=3,
        total=4,
        source="S",
        copied=[
            CopiedStage(
                folder="10-extract", made_in="R", finished_at="2026-10-25T09:10:00Z",
                outputs=[f"{T_DIR}/pages.json", f"{T_DIR}/notes/a.md"],
            ),
            CopiedStage(
                folder="20-classify", made_in="S", finished_at="2026-10-25T09:20:00Z",
                outputs=[f"{T_DIR}/labels.csv"],
            ),
        ],
        warnings=["Run U has newer results of 10-extract."],
    )
    sources = {
        f"{T_DIR}/pages.json": f"{S_DIR}/pages.json",
        f"{T_DIR}/notes/a.md": f"{S_DIR}/notes/a.md",
        f"{T_DIR}/labels.csv": f"{S_DIR}/labels.csv",
    }
    header = stage_run_header(
        run_id="T",
        agent="a",
        model=MODEL,
        created_at="2026-10-25T10:00:00Z",
        record=record,
        sources=sources,
        sizes_total=13_002_342,
        warnings=["Upstream Output x.md of agent z is stale: y"],
    )
    assert header == (
        "# Stage run T\n"
        "\n"
        "Agent: a. Model: zai (glm-5.3-flash). Started: 2026-10-25T10:00:00Z.\n"
        "Stage: 30-report (3 of 4). Only this stage runs. The later stages do not run.\n"
        "Source run: S, the newest run in which 20-classify finished.\n"
        "  10-extract: made in run R; 2 files copied.\n"
        "  20-classify: made in run S; 1 files copied.\n"
        "Copied into this folder (3 files, 12 MB):\n"
        f"  {T_DIR}/pages.json (from {S_DIR}/pages.json)\n"
        f"  {T_DIR}/notes/a.md (from {S_DIR}/notes/a.md)\n"
        f"  {T_DIR}/labels.csv (from {S_DIR}/labels.csv)\n"
        "Warning: Run U has newer results of 10-extract.\n"
        "Warning: Upstream Output x.md of agent z is stale: y\n"
    )

    many = {f"{T_DIR}/f{n:02d}.txt": f"{S_DIR}/f{n:02d}.txt" for n in range(52)}
    cut = stage_run_header(
        run_id="T",
        agent="a",
        model=MODEL,
        created_at="2026-10-25T10:00:00Z",
        record=record.model_copy(
            update={
                "copied": [
                    CopiedStage(
                        folder="10-extract", made_in="S", finished_at="t", outputs=list(many)
                    )
                ],
                "warnings": [],
            }
        ),
        sources=many,
        sizes_total=52,
        warnings=[],
    )
    lines = cut.splitlines()
    assert "Copied into this folder (52 files, 52 B):" in lines
    listed = [line for line in lines if line.startswith(f"  {T_DIR}/")]
    assert len(listed) == 50 and listed[-1] == f"  {T_DIR}/f49.txt (from {S_DIR}/f49.txt)"
    assert lines[-1] == "  … and 2 more"


def test_the_first_stage_header_says_no_earlier_stage():
    header = stage_run_header(
        run_id="T",
        agent="a",
        model=MODEL,
        created_at="2026-10-25T10:00:00Z",
        record=StageRunRecord(stage="10-extract", position=1, total=3, source=None, copy_done=True),
        sources={},
        sizes_total=0,
        warnings=[],
    )
    assert header == (
        "# Stage run T\n"
        "\n"
        "Agent: a. Model: zai (glm-5.3-flash). Started: 2026-10-25T10:00:00Z.\n"
        "Stage: 10-extract (1 of 3). Only this stage runs. The later stages do not run.\n"
        "No earlier stage: no source run. Only the wired inputs.\n"
    )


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
