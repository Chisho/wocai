"""Sizes and file counts in text. The sizes use the same words as the
frontend's `formatSize`."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def size_text(n: int) -> str:
    """`812 B`, `2.0 KB`, `9.0 MB`, `14 MB`: below 1024 the bytes; else KB, MB
    or GB with one decimal below 10 and a whole number from 10. Rounds half up
    on the exact value, as JavaScript's `toFixed` and `Math.round` do."""
    if n < 1024:
        return f"{n} B"
    units = ("KB", "MB", "GB")
    value = n / 1024
    unit = 0
    while value >= 1024 and unit < len(units) - 1:
        value /= 1024
        unit += 1
    exact = Decimal(value)
    if value < 10:
        number = str(exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    else:
        number = str(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return f"{number} {units[unit]}"


def files_text(n: int) -> str:
    """A count of files in text: `no files`, `1 file`, `2 files`. The one
    form of each count text of a stage run (the report header, the `[copy]`
    line of run.log, the history summary of the copy)."""
    if n == 0:
        return "no files"
    return "1 file" if n == 1 else f"{n} files"
