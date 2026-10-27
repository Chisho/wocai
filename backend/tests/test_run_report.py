from wocai.runtime.report import (
    RUN_LOG_STREAM_CAP,
    SUMMARY_LOG_CAP,
    log_line,
    report_header,
    stage_run_header,
    stage_section,
    stream_lines,
    summary_lines,
)
from wocai.store.runstate import CopiedStage, StageRunRecord
from wocai.runtime.scripts import TRUNCATION_NOTE_START


def section(**overrides) -> str:
    fields = dict(
        stage_folder="10-extract",
        when="2026-09-02",
        status="finished",
        attempt=1,
        report="Read 10 pages and wrote 175 items.",
        outputs=("agents/extractor/runs/r1/10-items.csv",),
        ended_by="finish_stage",
        duration_s=95,
        time_limit_s=1200,
        session_file="10-extract/copilot-session.md",
    )
    fields.update(overrides)
    return stage_section(**fields)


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


def footer(**overrides) -> str:
    """The closing line of a section: the line that starts with "outputs:"."""
    return next(line for line in section(**overrides).splitlines() if line.startswith("outputs: "))


def test_the_footer_gives_the_outputs_how_the_attempt_ended_its_time_and_the_limit():
    """copilot-local design §8.2: no spend, the time and how it ended."""
    assert footer() == (
        "outputs: 10-items.csv; ended: the agent ran wocai finish-stage; time: 1 min 35 s (limit 20 min)"
    )


def test_each_way_an_attempt_ends_has_its_words():
    words = {
        "fail_stage": "the agent ran wocai fail-stage",
        "no_result": "Copilot ended without wocai finish-stage or wocai fail-stage",
        "copilot_error": "Copilot CLI did not start or exited with an error",
        "time_limit": "the stage passed its time limit",
        "internal_error": "Wocai hit an internal error",
        "cancelled": "the run was cancelled",
    }
    for ended_by, said in words.items():
        assert f"ended: {said};" in footer(ended_by=ended_by, status="failed")


def test_an_attempt_the_backend_stop_ended_says_so_and_has_no_time():
    """An attempt that a stop ended has no end time: the time is said to be
    missing, never shown as a zero."""
    assert footer(ended_by=None, duration_s=None, status="interrupted") == (
        "outputs: 10-items.csv; ended: the backend stopped during this attempt; "
        "time: not measured (limit 20 min)"
    )


def test_a_short_attempt_and_a_limit_in_seconds_are_said_in_seconds():
    assert footer(duration_s=42, time_limit_s=90).endswith("time: 42 s (limit 90 s)")


def test_no_limit_recorded_adds_no_limit():
    assert footer(time_limit_s=None).endswith("time: 1 min 35 s")


def test_the_copilot_session_file_is_named_after_the_footer():
    text = section()
    assert text.endswith("\nCopilot session: 10-extract/copilot-session.md\n")
    assert "Copilot session" not in section(session_file=None)


def test_no_spend_in_a_section():
    assert "tokens" not in section() and "iterations" not in section()


def test_a_stage_with_no_outputs_says_none_rather_than_leaving_a_gap():
    assert footer(outputs=()).startswith("outputs: none;")


def test_the_header_names_the_run_the_agent_and_the_model():
    header = report_header(
        run_id="20260902-101500",
        agent="extractor",
        model="gpt-5",
        created_at="2026-09-02T10:15:00Z",
    )
    assert "20260902-101500" in header
    assert "extractor" in header
    assert "Copilot model: gpt-5\n" in header
    assert header.startswith("# ")


def test_a_header_with_no_model_names_the_default_of_copilot():
    header = report_header(run_id="r1", agent="a", model=None, created_at="2026-09-02T10:15:00Z")
    assert "Copilot model: the default of Copilot\n" in header


def test_a_full_run_header_gives_each_warning_after_the_model_line():
    header = report_header(
        run_id="r1",
        agent="b",
        model="gpt-5",
        created_at="2026-10-25T10:00:00Z",
        warnings=["Upstream Output report.md of agent a is stale: x", "second"],
    )
    assert header == (
        "# Run Report — b / r1\n\n"
        "Started: 2026-10-25T10:00:00Z\n"
        "Copilot model: gpt-5\n"
        "Warning: Upstream Output report.md of agent a is stale: x\n"
        "Warning: second\n"
    )


MODEL = "gpt-5"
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
        "Agent: a. Copilot model: gpt-5. Started: 2026-10-25T10:00:00Z.\n"
        "Stage: 30-report (3 of 4). Only this stage runs. The later stages do not run.\n"
        "Source run: S, the newest run in which 20-classify finished.\n"
        "  10-extract: made in run R; 2 files copied.\n"
        "  20-classify: made in run S; 1 file copied.\n"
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
        "Agent: a. Copilot model: gpt-5. Started: 2026-10-25T10:00:00Z.\n"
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


def test_a_stream_the_cap_cut_says_so_first_and_keeps_the_executors_note():
    note = f"{TRUNCATION_NOTE_START}9000 bytes produced, first 1024 kept]\n"
    assert stream_lines("stdout", "hi" + note, True).splitlines() == [
        "    stdout | … (the output cap did not keep all of this stream; the last line tells more)",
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
