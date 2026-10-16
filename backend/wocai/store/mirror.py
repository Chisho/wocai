"""The watcher's last-known state (CR-004 delta 8): what each file on the
recording surface last looked like, so a change made outside the app has a
before-content. Hash + size + mtime in history/mirror.json; the bytes
themselves in the shared blob store when the file is under the mirror cap.
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, Field

from wocai.store import confined
from wocai.store.history import HISTORY_DIR, BlobStore, FileOp, sha256
from wocai.store.layout import ENV_IN, ENV_TXT, WORKFLOW_DIR
from wocai.store.paths import (
    ASSISTANT_MEMORY,
    PathError,
    is_usable_relpath,
    normalize_relpath,
    resolve_in_project,
)

MIRROR_FILE = "mirror.json"

_SKIP_NAMES = {".canvas.json.tmp", "__pycache__"}


def _is_temp_name(part: str) -> bool:
    """An in-flight write's tmp, an editor's backup or swap file, a
    reorder's holding folder. A legitimate dot-file such as files/.env is
    not a temp name and stays on the surface."""
    return (
        part in _SKIP_NAMES
        or part.startswith(".reorder-")
        or part.endswith(".tmp")
        or part.endswith("~")
        or (part.startswith(".") and part.endswith(".swp"))
    )


def is_temp_path(relpath: str) -> bool:
    """Any segment a temp name: never recorded, never broadcast."""
    return any(_is_temp_name(p) for p in PurePosixPath(relpath).parts)


def on_surface(relpath: str) -> bool:
    """canvas.json, files/**, the Assistant's memory file, the environment's
    requirements.in and requirements.txt, and an agent's soul, settings,
    workflow and workspace. Not runs/ or environment/logs/ (records), not
    history/ or the rest of assistant/ (store-owned), not temp names an
    in-flight write or a reorder leaves behind."""
    parts = PurePosixPath(relpath).parts
    if not parts or is_temp_path(relpath):
        return False
    if relpath in ("canvas.json", ENV_IN, ENV_TXT):
        return True
    if parts[0] == "files":
        return True
    if relpath == ASSISTANT_MEMORY:
        return True
    if parts[0] == "agents" and len(parts) >= 3:
        return parts[2] in ("soul.md", "agent.json", WORKFLOW_DIR, "workspace")
    return False


class MirrorEntry(BaseModel):
    # A sha and nothing else: mirror.json is a file a human can edit, and the
    # sha is looked up as a path in history/blobs/ (`BlobStore.relpath` gates
    # it too). An entry that fails this makes the whole file unreadable.
    sha: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int
    mtime_ns: int


class Mirror:
    def __init__(self, project_root: Path, blobs: BlobStore, cap: int) -> None:
        self.root = project_root
        self.blobs = blobs
        self.cap = cap
        self.relpath = f"{HISTORY_DIR}/{MIRROR_FILE}"
        self.state: dict[str, MirrorEntry] = {}
        self.dirty = False
        self.superseded_since_collect = 0
        """Copies in the blob store that a refresh replaced — a file the
        mirror re-read after an uncaptured write. Garbage unless an entry
        happens to cite the same content; `apply` has `HistoryIndex.prune`
        collect what nothing cites once this passes `MIRROR_COLLECT_EVERY`,
        and resets it."""
        self.unreadable = False
        """mirror.json was there but did not parse: the last-known state is
        lost, and the next scan must treat the project as never seen."""

    def exists(self) -> bool:
        """history/mirror.json is on disk. A project with none has never
        been scanned."""
        return confined.is_file(self.root, self.relpath)

    def load(self) -> None:
        if not self.exists():
            return
        try:
            raw = json.loads(confined.read_text(self.root, self.relpath))
            self.state = {}
            for key, value in raw.items():
                try:
                    rel = normalize_relpath(key).as_posix()
                except PathError:
                    continue  # a key a human mangled: drop it, keep the rest
                self.state[rel] = MirrorEntry(**value)
        except (ValueError, TypeError, AttributeError, PathError):
            self.state = {}
            self.unreadable = True

    def save(self) -> None:
        confined.ensure_folder(self.root, HISTORY_DIR)
        confined.write_text(
            self.root,
            self.relpath,
            json.dumps({k: v.model_dump() for k, v in self.state.items()}, indent=0),
        )
        self.dirty = False
        self.unreadable = False

    def refresh(self, relpath: str) -> tuple[str | None, bool]:
        """Bring one path up to date with disk. Returns (sha or None if
        absent, captured) — captured means the bytes are in the blob store.

        A read that fails between the existence check and the bytes (an
        editor's tmp-and-rename save, a permission hiccup on a bind mount)
        leaves the mirror as it was and reports the mirror's own sha: to the
        caller that is "no change", and the next event tells the truth.

        The bytes and the stat come from one descriptor that `confined`
        opened without following a link: a link at any component raises
        PathError, also when a script put it there after the check
        (security C1)."""
        resolve_in_project(self.root, relpath)
        if confined.kind(self.root, relpath) not in ("file", "link"):
            self.forget(relpath)
            return None, True
        try:
            with confined.open_file(self.root, relpath) as handle:
                data = handle.read()
                stat = os.fstat(handle.fileno())
        except PathError as exc:
            if exc.code == "path_outside_project":
                raise
            self.forget(relpath)  # no longer a regular file
            return None, True
        except OSError:
            known = self.state.get(relpath)
            return (known.sha if known else None), known is not None and self.blobs.has(known.sha)
        digest = sha256(data)
        entry = MirrorEntry(sha=digest, size=stat.st_size, mtime_ns=stat.st_mtime_ns)
        known = self.state.get(relpath)
        if known != entry:
            if known is not None and known.sha != digest:
                self.superseded_since_collect += 1
            self.state[relpath] = entry
            self.dirty = True
        if len(data) <= self.cap:
            self.blobs.put(data)
            return digest, True
        return digest, False

    def update_from_ops(self, ops: list[FileOp]) -> None:
        """After an own write: the mirror follows every surface path Tx
        touched, so the watcher's echo of that write hashes equal and is
        dropped. A move re-keys every path under the old prefix."""
        for op in ops:
            if op.op == "write":
                if on_surface(op.path):
                    self.refresh(op.path)
            elif op.op == "move" and op.to is not None:
                self._forget_under(op.path, include_self=True)
                what = confined.kind(self.root, op.to)
                if what == "file":
                    if on_surface(op.to):
                        self.refresh(op.to)
                elif what == "dir":
                    for rel in confined.walk_files(self.root, op.to):
                        # A name the store cannot use is skipped, the rule
                        # of `commands/disk.py`'s `_under_disk_path`.
                        if on_surface(rel) and is_usable_relpath(rel):
                            self.refresh(rel)
            elif op.op == "dir" and op.after == "0":
                self._forget_under(op.path, include_self=False)

    def forget(self, relpath: str) -> None:
        """Drop one path's last-known state: the file is gone, or it became
        something the store may not read (a link). Its copy in the blob
        store is then garbage unless an entry cites it."""
        if self.state.pop(relpath, None) is not None:
            self.dirty = True
            self.superseded_since_collect += 1

    def _forget_under(self, prefix: str, *, include_self: bool) -> None:
        for key in [k for k in self.state if (include_self and k == prefix) or k.startswith(prefix + "/")]:
            self.state.pop(key)
            self.dirty = True

    def scan(self) -> list[str]:
        """Surface paths whose size or mtime differ from the mirror, plus
        mirrored paths that are gone. Cheap: stat only, no hashing.

        A link is not reported (security M-4, C1): `refresh` refuses every
        link, and reporting it on every scan would only repeat that
        refusal. The walk never enters a folder link, so every file it
        yields sits under real folders."""
        changed: list[str] = []
        seen: set[str] = set()
        for rel in confined.walk_files(self.root, "."):
            # A name the store cannot use gets no entry (`_under_disk_path`),
            # and must not stop the scan of the rest of the project.
            if not on_surface(rel) or not is_usable_relpath(rel):
                continue
            stat = confined.lstat(self.root, rel)
            if stat is None:
                continue  # gone since the walk
            seen.add(rel)
            known = self.state.get(rel)
            if known is None or known.size != stat.st_size or known.mtime_ns != stat.st_mtime_ns:
                changed.append(rel)
        changed.extend(k for k in self.state if k not in seen)
        return changed
