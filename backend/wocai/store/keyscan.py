"""A scan of streamed bytes for the configured API keys (Pass 5, M3).

The export feeds the bytes of each project file, block by block, to a
`FileScan`. A key cut over two blocks is found because the scan keeps the
last `longest key - 1` bytes of the stream. The scanner holds the keys, so it
never shows them: `repr` gives the count only.
"""

from __future__ import annotations

from collections.abc import Iterable


class KeyScanner:
    def __init__(self, keys: Iterable[str]) -> None:
        # An empty key would match every block, so it is never stored.
        self._keys = tuple(key.encode("utf-8") for key in keys if key)

    def new_file(self) -> FileScan:
        return FileScan(self._keys)

    def __repr__(self) -> str:
        return f"KeyScanner({len(self._keys)} keys)"


class FileScan:
    """The scan of one file. A new file starts with no tail."""

    def __init__(self, keys: tuple[bytes, ...]) -> None:
        self._keys = keys
        self._keep = max((len(key) for key in keys), default=1) - 1
        self._tail = b""
        self._hit = False

    def feed(self, block: bytes) -> bool:
        """True when a key is in the bytes fed so far."""
        if self._hit or not self._keys:
            return self._hit
        window = self._tail + block
        self._hit = any(key in window for key in self._keys)
        self._tail = window[-self._keep :] if self._keep else b""
        return self._hit

    def __repr__(self) -> str:
        return "FileScan()"
