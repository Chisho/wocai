"""Tx — the recording filesystem facade every handler writes through.

Before-content cannot be forgotten: the facade reads the old bytes into the
blob store before it writes, and records one FileOp per disk effect, so
`apply` builds the history entry from `tx.ops` without any handler knowing
history exists. Handlers read and check the disk through `confined` with
`tx.root`; only writes go through here. Every disk access here goes through
`confined` too: it opens each path relative to the project folder without
following a link (security C1).
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Callable, Iterable

from wocai.store import confined
from wocai.store.history import BlobStore, FileOp, sha256
from wocai.store.paths import PathError, refuse_unusable, resolve_in_project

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

    def _check(self, relpath: str) -> None:
        """The name check: inside the project, no `..`. The disk access
        after it goes through `confined`, which refuses a link at any
        component — also a link a script puts on the path after this
        check."""
        resolve_in_project(self.root, relpath)

    def _snapshot(self, relpath: str) -> tuple[str | None, bool]:
        """(before sha or None, captured). Reads the old bytes only when
        capture is on; a file over the cap is hashed in blocks, not read
        whole, and not stored. A link at the name is read through
        `confined`, which refuses it."""
        self._check(relpath)
        what = confined.kind(self.root, relpath)
        if what not in ("file", "link"):
            return None, self.capture
        if not self.capture:
            return None, False
        info = confined.lstat(self.root, relpath)
        if what == "file" and info is not None and info.st_size > self.blob_cap:
            self.over_cap.append(relpath)
            return confined.file_sha256(self.root, relpath), False
        data = confined.read_bytes(self.root, relpath)
        # The file can grow after the size check.
        if len(data) > self.blob_cap:
            self.over_cap.append(relpath)
            return sha256(data), False
        return self.blobs.put(data), True

    def _ensure_parents(self, relpath: str) -> None:
        parts = PurePosixPath(relpath).parts[:-1]
        for depth in range(1, len(parts) + 1):
            folder = PurePosixPath(*parts[:depth]).as_posix()
            if not confined.exists(self.root, folder):
                confined.mkdir(self.root, folder)
                self.ops.append(
                    FileOp(op="dir", path=folder, before="0", after="1", captured=self.capture)
                )

    def _write_op(self, relpath: str, before: str | None, data: bytes, captured: bool) -> None:
        after = sha256(data) if self.capture else None
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))

    # -- writes -------------------------------------------------------

    def write_bytes(self, relpath: str, data: bytes) -> None:
        """tmp + rename (`confined.write_bytes`): a reader that polls the
        file mid-write (run.json, canvas.json) never sees half of one."""
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        confined.write_bytes(self.root, relpath, data)
        self._write_op(relpath, before, data, captured)

    def copy_from(self, relpath: str, source_relpath: str, *, max_bytes: int) -> int:
        """Copy the project file `source_relpath` to `relpath` in blocks
        (`confined.write_stream`): a file of 256 MiB is never held in
        memory. The source is opened through `confined.open_file`: a link at
        any component and anything but a regular file are refused. The
        source is opened before a parent folder is made, so a refused
        source writes nothing. Gives the bytes copied."""
        self._check(source_relpath)
        before, captured = self._snapshot(relpath)
        with confined.open_file(self.root, source_relpath) as source:
            self._ensure_parents(relpath)
            size, digest = confined.write_stream(self.root, relpath, source, max_bytes=max_bytes)
        after = digest if self.capture else None
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))
        return size

    def copy_new(
        self,
        folder: str,
        names: Iterable[str],
        source_relpath: str,
        *,
        max_bytes: int,
        too_large: Callable[[int], PathError],
    ) -> str:
        """Copy the project file `source_relpath` to a NEW file in the
        existing `folder`, at the first of `names` that nothing holds when
        the file is made (`confined.write_stream_new`): it never replaces a
        file, also one that appears after the caller looked (Save a copy).
        The copy is streamed, never held whole in memory. Nothing was at the
        name, so the op's `before` is None. Gives the path written."""
        self._check(source_relpath)
        self._check(folder)
        with confined.open_file(self.root, source_relpath) as source:
            name, _size, digest = confined.write_stream_new(
                self.root, folder, names, source, max_bytes=max_bytes, too_large=too_large
            )
        relpath = f"{folder}/{name}"
        after = digest if self.capture else None
        self.ops.append(
            FileOp(op="write", path=relpath, before=None, after=after, captured=self.capture)
        )
        return relpath

    def write_text(self, relpath: str, text: str) -> None:
        # utf-8, LF pinned: the caller's own "\n" is written as it is.
        self.write_bytes(relpath, text.encode("utf-8"))

    def append_text(self, relpath: str, text: str) -> None:
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        # The caller's own "\n" is written literally (run.log on Windows).
        confined.append_bytes(self.root, relpath, text.encode("utf-8"))
        after = sha256(confined.read_bytes(self.root, relpath)) if self.capture else None
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))

    def unlink(self, relpath: str) -> None:
        before, captured = self._snapshot(relpath)
        confined.unlink(self.root, relpath)
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=None, captured=captured))

    def mkdir(self, relpath: str) -> None:
        """Every level actually created gets its own dir-op, so undo can
        remove exactly the folders this command made."""
        self._check(relpath)
        parts = PurePosixPath(relpath).parts
        for depth in range(1, len(parts) + 1):
            folder = PurePosixPath(*parts[:depth]).as_posix()
            if not confined.exists(self.root, folder):
                confined.mkdir(self.root, folder)
                self.ops.append(
                    FileOp(op="dir", path=folder, before="0", after="1", captured=self.capture)
                )

    def rmdir(self, relpath: str) -> None:
        """Remove one empty folder — the reverse of a recorded mkdir."""
        self._check(relpath)
        confined.rmdir(self.root, relpath)
        self.ops.append(FileOp(op="dir", path=relpath, before="1", after="0", captured=self.capture))

    def rmtree(self, relpath: str) -> None:
        """Files first (each captured), then folders deepest first, so the
        reversed op list recreates folders before the files inside them.

        A file that cannot be read stops the capture, and nothing is
        removed or recorded. When a program holds a file, the removal stops
        there and leaves the rest. Only the ops of what really went are
        recorded, and only a file that went counts as over the cap, so the
        partial entry of `apply` is true and its undo restores just that."""
        self._check(relpath)
        # `confined.walk` lists a link or a junction under its own path and
        # never enters it or reads through it; the folder removal removes
        # the link itself and the target survives.
        entries = confined.walk(self.root, relpath)
        # Before the first op: a name the store cannot read would fail the
        # walk below halfway, with ops recorded and nothing removed (SPEC §12).
        refuse_unusable([rel for rel, _ in entries])
        files = sorted(rel for rel, what in entries if what in ("file", "link"))
        folders = sorted(
            (rel for rel, what in entries if what == "dir"),
            key=lambda rel: len(PurePosixPath(rel).parts),
            reverse=True,
        )
        links = {rel for rel, what in entries if what == "link"}
        above_cap = len(self.over_cap)
        ops: list[FileOp] = []
        for rel in files:
            if rel in links:
                before, captured = None, self.capture
            else:
                before, captured = self._snapshot(rel)
            ops.append(FileOp(op="write", path=rel, before=before, after=None, captured=captured))
        for rel in folders:
            ops.append(FileOp(op="dir", path=rel, before="1", after="0", captured=self.capture))
        ops.append(FileOp(op="dir", path=relpath, before="1", after="0", captured=self.capture))
        try:
            confined.rmtree(self.root, relpath)
        except OSError:
            self.ops.extend(op for op in ops if not confined.exists(self.root, op.path))
            self.over_cap[above_cap:] = [
                path for path in self.over_cap[above_cap:] if not confined.exists(self.root, path)
            ]
            raise
        self.ops.extend(ops)

    def move(self, old: str, new: str) -> None:
        self._check(old)
        self._check(new)
        if confined.kind(self.root, old) == "dir":
            # The mirror follows every file of a moved folder: a name it
            # cannot use is refused before the move (SPEC §12).
            refuse_unusable([rel for rel, _ in confined.walk(self.root, old)])
        confined.rename(self.root, old, new)
        self.ops.append(FileOp(op="move", path=old, to=new, captured=self.capture))

    def record_external(
        self, relpath: str, before: str | None, after: str | None, captured: bool
    ) -> None:
        """For the watcher: a change that already happened on disk.
        Records the op without touching the file."""
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))
