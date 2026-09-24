"""Tx — the recording filesystem facade every handler writes through.

Before-content cannot be forgotten: the facade reads the old bytes into the
blob store before it writes, and records one FileOp per disk effect, so
`apply` builds the history entry from `tx.ops` without any handler knowing
history exists. Reads and existence checks stay on plain `Path` through
`tx.root`; only writes go through here. This is the one place inside the
store, beside `write_canvas`, `BlobStore` and `LogFile`, that touches a
project's files.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from wocai.store.history import BlobStore, FileOp, sha256
from wocai.store.paths import resolve_in_project

if TYPE_CHECKING:
    from wocai.store.mirror import Mirror


class Tx:
    def __init__(
        self,
        *,
        root: Path,
        blobs: BlobStore,
        capture: bool,
        blob_cap: int,
        mirror: Mirror | None = None,
    ) -> None:
        self.root = root
        self.blobs = blobs
        self.capture = capture
        self.blob_cap = blob_cap
        # The project's last-known disk state; `apply` sets it so the
        # watcher's handler can compare a changed path with what the app
        # last saw, and so `apply` can bring it up to date after any write.
        self.mirror = mirror
        self.ops: list[FileOp] = []
        # Paths whose earlier content the entry cannot restore: hashed but
        # not stored (over the cap), or mirrored with the bytes gone from
        # the blob store. Either makes the entry not reversible, each with
        # its own reason.
        self.over_cap: list[str] = []
        self.lost: list[str] = []

    # -- helpers ------------------------------------------------------

    def _abs(self, relpath: str) -> Path:
        return resolve_in_project(self.root, relpath)

    def _snapshot(self, relpath: str) -> tuple[str | None, bool]:
        """(before sha or None, captured). Reads the old bytes only when
        capture is on; a file over the cap is hashed but not stored."""
        target = self._abs(relpath)
        if not target.is_file():
            return None, self.capture
        if not self.capture:
            return None, False
        data = target.read_bytes()
        if len(data) > self.blob_cap:
            self.over_cap.append(relpath)
            return sha256(data), False
        return self.blobs.put(data), True

    def _ensure_parents(self, relpath: str) -> None:
        parts = PurePosixPath(relpath).parts[:-1]
        for depth in range(1, len(parts) + 1):
            folder = PurePosixPath(*parts[:depth]).as_posix()
            if not self._abs(folder).exists():
                self._abs(folder).mkdir()
                self.ops.append(
                    FileOp(op="dir", path=folder, before="0", after="1", captured=self.capture)
                )

    def _write_op(self, relpath: str, before: str | None, data: bytes, captured: bool) -> None:
        after = sha256(data) if self.capture else None
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))

    # -- writes -------------------------------------------------------

    def write_bytes(self, relpath: str, data: bytes) -> None:
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        self._abs(relpath).write_bytes(data)
        self._write_op(relpath, before, data, captured)

    def write_text(self, relpath: str, text: str) -> None:
        # utf-8, LF pinned: the same bytes `Path.write_text(..., newline="\n")` wrote.
        self.write_bytes(relpath, text.encode("utf-8"))

    def write_atomic(self, relpath: str, text: str) -> None:
        """tmp + os.replace, for a file a reader may poll mid-write (run.json)."""
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        target = self._abs(relpath)
        data = text.encode("utf-8")
        tmp = target.parent / f".{target.name}.tmp"
        tmp.write_bytes(data)
        os.replace(tmp, target)
        self._write_op(relpath, before, data, captured)

    def append_text(self, relpath: str, text: str) -> None:
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        target = self._abs(relpath)
        # newline="" so the caller's own "\n" is written literally (run.log on Windows).
        with open(target, "a", encoding="utf-8", newline="") as handle:
            handle.write(text)
        after = sha256(target.read_bytes()) if self.capture else None
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))

    def unlink(self, relpath: str) -> None:
        before, captured = self._snapshot(relpath)
        self._abs(relpath).unlink()
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=None, captured=captured))

    def mkdir(self, relpath: str) -> None:
        """Every level actually created gets its own dir-op, so undo can
        remove exactly the folders this command made."""
        parts = PurePosixPath(relpath).parts
        for depth in range(1, len(parts) + 1):
            folder = PurePosixPath(*parts[:depth]).as_posix()
            if not self._abs(folder).exists():
                self._abs(folder).mkdir()
                self.ops.append(
                    FileOp(op="dir", path=folder, before="0", after="1", captured=self.capture)
                )

    def rmdir(self, relpath: str) -> None:
        """Remove one empty folder — the reverse of a recorded mkdir."""
        self._abs(relpath).rmdir()
        self.ops.append(FileOp(op="dir", path=relpath, before="1", after="0", captured=self.capture))

    def rmtree(self, relpath: str) -> None:
        """Files first (each captured), then folders deepest first, so the
        reversed op list recreates folders before the files inside them."""
        top = self._abs(relpath)
        # Nested paths are derived lexically, never through resolve(): a
        # symlink inside the tree is recorded under its own path, not its
        # target's, and is never read through — shutil.rmtree unlinks the
        # link itself and the target survives.
        entries = list(top.rglob("*"))
        files = sorted(
            (p for p in entries if p.is_symlink() or p.is_file()), key=lambda p: p.as_posix()
        )
        folders = sorted(
            (p for p in entries if p.is_dir() and not p.is_symlink()),
            key=lambda p: len(p.parts),
            reverse=True,
        )
        for file in files:
            rel = f"{relpath}/{file.relative_to(top).as_posix()}"
            if file.is_symlink():
                before, captured = None, self.capture
            else:
                before, captured = self._snapshot(rel)
            self.ops.append(FileOp(op="write", path=rel, before=before, after=None, captured=captured))
        for folder in folders:
            rel = f"{relpath}/{folder.relative_to(top).as_posix()}"
            self.ops.append(FileOp(op="dir", path=rel, before="1", after="0", captured=self.capture))
        self.ops.append(FileOp(op="dir", path=relpath, before="1", after="0", captured=self.capture))
        shutil.rmtree(top)

    def move(self, old: str, new: str) -> None:
        os.replace(self._abs(old), self._abs(new))
        self.ops.append(FileOp(op="move", path=old, to=new, captured=self.capture))

    def record_external(
        self, relpath: str, before: str | None, after: str | None, captured: bool
    ) -> None:
        """For the watcher (Task 3): a change that already happened on disk.
        Records the op without touching the file."""
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))
