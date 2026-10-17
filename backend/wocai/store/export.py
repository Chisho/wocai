"""Export of a project (Pass 5): the plan, which names go into the archive.

The plan walks the project with `confined` only, so it enters no link, and it
lists only the parts of a project the app owns (`transfer_format.app_part`).
A name in those parts that cannot go out (a dot name, a temp name, a name the
app cannot use, a link, a FIFO) is left out and counted; a name in no part is
not counted. The plan refuses the export when the archive could not be
imported again (`export_refused`)."""

from __future__ import annotations

import stat
import unicodedata
from pathlib import Path
from typing import Literal, NamedTuple

from wocai.store import confined, transfer_format
from wocai.store.paths import CANVAS_FILE, PathError, printable_cut


class ExportEntry(NamedTuple):
    relpath: str
    kind: Literal["file", "dir"]
    size: int


class ExportPlan(NamedTuple):
    entries: list[ExportEntry]
    """Parents before their children."""
    left_out: int
    content_bytes: int
    files: int


def _refused(message: str) -> PathError:
    return PathError("export_refused", message)


class _Walk:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.entries: list[ExportEntry] = []
        self.left_out = 0
        self.content_bytes = 0
        self.files = 0
        self.examined = 0
        self.folded: dict[str, str] = {}

    def run(self) -> ExportPlan:
        found = confined.kind(self.root, CANVAS_FILE)
        if found is None:
            raise _refused(f"{CANVAS_FILE} is missing; this folder is not a project")
        if found != "file":
            raise _refused(f"{CANVAS_FILE} is not a regular file")
        self.visit(())
        return ExportPlan(self.entries, self.left_out, self.content_bytes, self.files)

    def visit(self, parent: tuple[str, ...]) -> None:
        relative = "/".join(parent) or "."
        try:
            names = confined.listdir(self.root, relative)
        except (FileNotFoundError, NotADirectoryError, PathError) as exc:
            gone = not isinstance(exc, PathError) or exc.code == "path_outside_project"
            if not parent or not gone:
                raise
            # The folder turned into a link or went away during the walk.
            self.drop("/".join(parent))
            self.left_out += 1
            return
        for name, kind in names:
            parts = (*parent, name)
            if kind in ("file", "dir"):
                if not transfer_format.app_part(parts, kind):
                    continue
            elif not (
                transfer_format.app_part(parts, "file") or transfer_format.app_part(parts, "dir")
            ):
                continue
            self.examined += 1
            if self.examined > transfer_format.EXPORT_MAX_ENTRIES:
                raise _refused(
                    f"The project has more than {transfer_format.EXPORT_MAX_ENTRIES:,} files and "
                    "folders to export. Remove files, then export."
                )
            if kind not in ("file", "dir") or transfer_format.segment_refusal(name) is not None:
                self.left_out += 1
                continue
            self.add(parts, kind)

    def add(self, parts: tuple[str, ...], kind: Literal["file", "dir"]) -> None:
        relpath = "/".join(parts)
        reason = transfer_format.path_refusal(relpath)
        if reason is not None:
            raise _refused(f"{printable_cut(relpath)}: {reason}. Rename or remove it, then export.")
        key = unicodedata.normalize("NFC", relpath).casefold()
        earlier = self.folded.setdefault(key, relpath)
        if earlier != relpath:
            raise _refused(
                f"{printable_cut(earlier)} and {printable_cut(relpath)} are the same name on a "
                "system that ignores case or accents. Rename one, then export."
            )
        if kind == "dir":
            self.entries.append(ExportEntry(relpath, "dir", 0))
            self.visit(parts)
            return
        info = confined.lstat(self.root, relpath)
        if info is None or not stat.S_ISREG(info.st_mode):
            self.left_out += 1  # gone, or no longer a regular file
            return
        self.entries.append(ExportEntry(relpath, "file", info.st_size))
        self.content_bytes += info.st_size
        self.files += 1

    def drop(self, folder: str) -> None:
        """Remove a folder and what the walk listed in it."""
        prefix = folder + "/"
        kept: list[ExportEntry] = []
        for entry in self.entries:
            if entry.relpath == folder or entry.relpath.startswith(prefix):
                self.folded.pop(
                    unicodedata.normalize("NFC", entry.relpath).casefold(), None
                )
                if entry.kind == "file":
                    self.content_bytes -= entry.size
                    self.files -= 1
            else:
                kept.append(entry)
        self.entries[:] = kept


def plan_export(root: Path) -> ExportPlan:
    """The files and folders of the project at `root` that an export holds."""
    return _Walk(root).run()
