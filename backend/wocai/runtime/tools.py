from __future__ import annotations

from typing import Callable, Protocol

from wocai.store.paths import PathError
from wocai.store.store import FolderNames, hidden_note
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

# A read that fills the context window becomes a provider 400 the model cannot
# recover from, and a large read stays in every later prompt: one 67 KB index
# made each later call cost about 24 000 tokens (BUG-033). So a read returns
# at most this much, and the rest is read by line with offset/limit or
# processed by a script.
READ_CAP_CHARS = 20_000
# The largest file read_file opens at all: the whole file is read and decoded
# before a window of it is cut (security M-1). Larger is a job for a script.
READ_MAX_BYTES = 50_000_000


class Toolset(Protocol):
    """What `run_loop` knows of a toolset (SPEC §6): the Assistant's toolset
    gives its tools, and the loop knows nothing else about what a tool does.
    """

    def specs(self) -> list[ToolSpec]: ...

    async def dispatch(self, call: ToolCall) -> ToolResult: ...


LINE_OFFSET = {
    "type": "integer",
    "minimum": 1,
    "description": "The first line to return, counting from 1. Default 1.",
}
LINE_LIMIT = {
    "type": "integer",
    "minimum": 1,
    "description": "The most lines to return. Default: as many as fit in one read.",
}


def read_window(path: str, text: str, arguments: dict, *, tail: bool = False) -> str:
    """What one read_file call returns (BUG-033): the lines asked for, at most
    READ_CAP_CHARS characters, cut at a line boundary, and a note whenever
    the result is not the whole file.

    The Assistant's read_file. `tail` gives the last lines that fit (right
    for run.log). A bad `offset` or `limit` raises PathError, which the
    toolset returns as a tool error.
    """
    offset = _line_number(arguments, "offset")
    limit = _line_number(arguments, "limit")
    if tail and (offset is not None or limit is not None):
        raise _MissingArgument(
            "invalid_name", "read_file takes 'tail' or 'offset'/'limit', not both."
        )
    # Lines end at "\n" only: str.splitlines also breaks on form feeds and
    # Unicode separators, and its line numbers would not match an editor's.
    # No per-line list anywhere (security M-1: a list of every line of a
    # 20 MB file of short lines peaked near 700 MB, on every paging call).
    # `str.count` and `str.find` run in C over the text; the Python loops
    # below walk at most one window, READ_CAP_CHARS characters.
    size = len(text)
    total = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    if offset is not None and offset > max(total, 1):
        raise _MissingArgument(
            "invalid_name", f"{path} has {total} lines, so offset {offset} is past its end."
        )

    line_cut = False
    if tail:
        # The first line start at or after size - READ_CAP_CHARS.
        start = max(0, size - READ_CAP_CHARS)
        if start > 0 and text[start - 1] != "\n":
            newline = text.find("\n", start)
            start = size if newline == -1 else newline + 1
        if start >= size and total:
            # The last line alone is over the cap: its end, marked.
            body = text[-READ_CAP_CHARS:]
            first = last = total
            line_cut = True
        else:
            body = text[start:]
            first, last = text.count("\n", 0, start) + 1, total
    else:
        first = offset or 1
        stop = total if limit is None else min(total, first - 1 + limit)
        begin = _line_start(text, first)
        end = begin
        last = first - 1
        bound = min(size, begin + READ_CAP_CHARS)
        while last < stop:
            newline = text.find("\n", end, bound)
            if newline != -1:
                end = newline + 1
            elif size <= bound and end < size:
                end = size  # the last line, unterminated, fits
            else:
                break  # the next line does not fit in this read
            last += 1
        if last == first - 1 and last < stop:
            # The first line alone is over the cap: its start, marked.
            last = first
            body = text[begin : begin + READ_CAP_CHARS]
            line_cut = True
        else:
            body = text[begin:end]

    if first <= 1 and last >= total and not line_cut:
        return body
    gap = "\n" if body.endswith("\n") else "\n\n"  # one blank line before the note
    return f"{body}{gap}{_window_note(path, len(text), total, first, last, line_cut, tail)}"


def _line_start(text: str, line: int) -> int:
    """The index where 1-based `line` starts: just after the (line - 1)th
    "\\n". A binary search on `str.count`, so finding line 2 000 000 is some
    25 scans in C rather than two million steps in Python."""
    low, high = 0, len(text)
    while low < high:
        middle = (low + high) // 2
        if text.count("\n", 0, middle) >= line - 1:
            high = middle
        else:
            low = middle + 1
    return low


def _window_note(
    path: str, chars: int, total: int, first: int, last: int, line_cut: bool, tail: bool
) -> str:
    """Says what the read left out and the exact call that reads on."""
    shown = f"lines {first}-{last}" if last > first else f"line {first}"
    parts = [f"[cut: {path} is {chars} characters in {total} lines; this shows {shown}."]
    if line_cut:
        parts.append(
            f"Line {last} alone is over {READ_CAP_CHARS} characters, so only its "
            f"{'end' if tail else 'start'} is shown; read it whole with a script."
        )
    if tail and first > 1:
        parts.append(f"For earlier lines, call read_file with offset=1 and limit={first - 1}.")
    if not tail and last < total:
        parts.append(f"For the rest, call read_file with offset={last + 1}.")
    parts.append("To work on the whole file at once, use a script.]")
    return " ".join(parts)


def _line_number(arguments: dict, field: str) -> int | None:
    value = arguments.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _MissingArgument(
            "invalid_name",
            f"read_file's '{field}' must be a line number: a whole number, 1 or more.",
        )
    return value


class _MissingArgument(PathError):
    """A tool called with the wrong shape. Carried as a PathError so the
    toolset turns it into a tool result as it does a path refusal."""


def list_files_result(path: str, listed: FolderNames) -> ToolResult:
    """`list_files` of the Assistant: one path a line, and
    a last line that counts the hidden names when there are some."""
    if listed.paths:
        lines = list(listed.paths)
    elif listed.skipped:
        lines = [f"{path} holds no usable name."]
    else:
        lines = [f"{path} is empty."]
    if listed.skipped:
        lines.append(f"({hidden_note(listed.skipped)})")
    return ToolResult(content="\n".join(lines))


SCRIPT_ARGS_MAX = 256
SCRIPT_ARG_MAX_CHARS = 4_096
SCRIPT_ARGS_MAX_TOTAL_CHARS = 65_536
"""The caps on a script's command-line arguments (SPEC §11)."""


def refuse_oversized_arguments(args: list[str]) -> None:
    """Refuse arguments over the caps, before a run folder is made."""
    if (
        len(args) > SCRIPT_ARGS_MAX
        or any(len(arg) > SCRIPT_ARG_MAX_CHARS for arg in args)
        or sum(len(arg) for arg in args) > SCRIPT_ARGS_MAX_TOTAL_CHARS
    ):
        raise PathError(
            "arguments_too_large",
            f"A script takes at most {SCRIPT_ARGS_MAX} arguments, each at most "
            f"{SCRIPT_ARG_MAX_CHARS:,} characters and {SCRIPT_ARGS_MAX_TOTAL_CHARS:,} characters in "
            "total. Write large data to a file and give its path.",
        )


def refuse_nul_arguments(args: list[str]) -> None:
    """Refuse an argument that holds a NUL character: Windows cannot put
    one on a command line, so the script could not start."""
    if any("\x00" in arg for arg in args):
        raise PathError(
            "invalid_name",
            "A script argument may not hold a NUL character (\\x00). Remove it, or write "
            "the data to a file and give its path.",
        )


def refuse_secret_arguments(
    holds_secret: Callable[[str], bool], path: str, args: list[str]
) -> None:
    """Refuse a script command line that holds a configured key. Redaction
    is not enough: the command line reaches the script's argv, which any
    process of the user can read."""
    if any(holds_secret(text) for text in (path, *args)):
        raise PathError("invalid_name", "A script argument may not hold an API key.")
