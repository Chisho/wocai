"""`read_window`, the paged read of the Assistant's read_file (BUG-033,
security M-1). The tests of the agents' read_file went with the agents'
toolset (copilot-local Task 5); the window itself is the same function."""

import tracemalloc

import pytest

from wocai.runtime.tools import READ_CAP_CHARS, read_window
from wocai.store.paths import PathError


def test_a_large_text_is_cut_at_a_line_with_a_note_that_says_how_to_read_on():
    text = "".join(f"row {n:05}\n" for n in range(10_000))  # 100 000 characters
    body, note = read_window("big.txt", text, {}).split("\n[cut: ")
    assert len(body) == READ_CAP_CHARS  # 2 000 whole lines of 10 characters
    assert body.endswith("row 01999\n")
    assert note == (
        "big.txt is 100000 characters in 10000 lines; this shows lines 1-2000. "
        "For the rest, call read_file with offset=2001. "
        "To work on the whole file at once, use a script.]"
    )
    rest = read_window("big.txt", text, {"offset": 2001})
    assert rest.startswith("row 02000\n")
    assert "this shows lines 2001-4000" in rest


def test_offset_and_limit_read_a_part_by_line():
    text = "".join(f"line {n}\n" for n in range(1, 11))
    part = read_window("ten.txt", text, {"offset": 4, "limit": 3})
    assert part.startswith("line 4\nline 5\nline 6\n\n[cut:")
    assert "this shows lines 4-6. For the rest, call read_file with offset=7." in part
    end = read_window("ten.txt", text, {"offset": 9})
    assert end.startswith("line 9\nline 10\n\n[cut:")
    assert "For the rest" not in end
    assert read_window("ten.txt", text, {"limit": 10}) == text


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"offset": 0}, "'offset' must be a line number"),
        ({"limit": "5"}, "'limit' must be a line number"),
        ({"offset": True}, "'offset' must be a line number"),
        ({"offset": 12}, "has 10 lines, so offset 12 is past its end"),
    ],
)
def test_a_bad_offset_or_limit_is_refused_with_why(arguments, message):
    text = "".join(f"line {n}\n" for n in range(1, 11))
    with pytest.raises(PathError, match=message):
        read_window("ten.txt", text, arguments)


def test_a_window_of_a_huge_text_of_short_lines_allocates_about_one_window():
    """Security M-1: a list of every line of 20 MB of "1\\n" peaked at 688 MB,
    on every paging call. The window is found by scanning the text, so a
    read allocates about what it returns."""
    text = "1\n" * 2_500_000  # 5 MB, 2.5 million lines
    for arguments, tail in (({}, False), ({"offset": 2_400_000}, False), ({}, True)):
        tracemalloc.start()
        try:
            result = read_window("big.txt", text, arguments, tail=tail)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 1_000_000, (arguments, tail, peak)
        assert "2500000 lines" in result
    assert read_window("big.txt", text, {"offset": 2_400_000}).startswith("1\n")
    assert "lines 2400001-2410000" in read_window("big.txt", text, {"offset": 2_400_001})
    assert "lines 2490001-2500000" in read_window("big.txt", text, {}, tail=True)


def test_the_window_matches_line_numbers_on_awkward_text():
    text = "a\n\nccc\r\nd"  # an empty line, a CRLF line, no final newline
    assert read_window("t", text, {}) == text
    assert read_window("t", text, {"offset": 2, "limit": 1}).startswith(
        "\n\n[cut: t is 9 characters in 4 lines; this shows line 2."
    )
    assert read_window("t", text, {"offset": 4}).startswith("d\n\n[cut:")
    assert read_window("t", "", {}) == ""
