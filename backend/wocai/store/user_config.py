"""User config (Phase 9, R1): the settings, the panel layouts and the
app-wide Assistant memory of the user, in `config/users/<user>/`.

Config, not project state, for the reasons `ConfigStore` gives: no history
entry, never in a project folder, so nothing here is undoable. The user id
is `current_author().id` — always `local`: Wocai has one user and the auth
seam is inert (SPEC §16). Each
file is written with `_write_atomic` (owner-only; a temp file, then a
rename). Each path is checked with `validate_segment` and
`resolve_in_project` before it is used.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from wocai.store.config import (
    MEMORY_HEADING_APP,
    ConfigStore,
    _write_atomic,
    memory_line,
    remove_fact,
)
from wocai.store.confined import replace_with_retry
from wocai.store.paths import PathError, resolve_in_project, validate_project_id, validate_segment

log = logging.getLogger(__name__)

Theme = Literal["light", "dark", "auto"]
Accent = Literal["blue", "purple", "pink", "orange", "green", "graphite"]
TextSize = Literal["small", "default", "large", "larger"]
PaletteMode = Literal["collapsed", "expanded"]

LAYOUT_MAX_BYTES = 65_536
"""The largest layout kept, serialized. A dockview layout of all panels is
a few KiB; a larger file is not a layout."""
USERS_DIR = "users"
SETTINGS_FILE = "settings.json"
LAYOUTS_DIR = "layouts"
MEMORY_FILE = "assistant-memory.md"


class Appearance(BaseModel):
    theme: Theme = "auto"
    accent: Accent = "blue"
    text_size: TextSize = "default"


class UserSettings(BaseModel):
    version: int = 1
    appearance: Appearance = Field(default_factory=Appearance)
    assistant_model: str | None = None
    """The label of the model this user's Assistant turns run on (R2)."""
    pins: list[str] = Field(default_factory=list)
    """Project ids, in the order the user pinned them."""


class ProjectLayout(BaseModel):
    dockview: dict
    """dockview's `SerializedDockview`. The backend does not read it; it
    checks only its size."""
    palette: PaletteMode = "collapsed"


def _first_error(exc: ValidationError | UnicodeDecodeError) -> str:
    if isinstance(exc, UnicodeDecodeError):
        return "not UTF-8 text"
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first["loc"])
    return f"{location}: {first['msg']}" if location else first["msg"]


class UserConfigStore:
    def __init__(self, config: ConfigStore) -> None:
        self._config = config
        self.root = config.config_root / USERS_DIR

    # -- paths ----------------------------------------------------------

    def _path(self, user: str, *parts: str) -> Path:
        """A path in the user's folder. The user id and each part are one
        safe name, and the resolved path stays in `config/users/`: a link
        put there by hand does not take a read or a write out of it."""
        validate_segment(user)
        for part in parts:
            validate_segment(part)
        return resolve_in_project(self.root, "/".join((user, *parts)))

    def _layout_path(self, user: str, project: str) -> Path:
        validate_project_id(project)
        return self._path(user, LAYOUTS_DIR, f"{project}.json")

    @staticmethod
    def _shown(user: str, *parts: str) -> str:
        """The name a message gives: relative to the config folder's parent,
        never an absolute container path."""
        return "/".join(("config", USERS_DIR, user, *parts))

    # -- settings -------------------------------------------------------

    def settings(self, user: str) -> UserSettings:
        """The defaults when the file is not there. A file that does not
        parse is named, never read as the defaults: a save over it would
        lose the pins and the model the user chose (RF4)."""
        path = self._path(user, SETTINGS_FILE)
        if not path.is_file():
            return UserSettings()
        try:
            return UserSettings.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, UnicodeDecodeError) as exc:
            raise PathError(
                "invalid_config",
                f"{self._shown(user, SETTINGS_FILE)} is not valid user settings. "
                "Correct the file or delete it.",
                detail=_first_error(exc),
            ) from exc

    def save_settings(self, user: str, settings: UserSettings) -> None:
        _write_atomic(self._path(user, SETTINGS_FILE), settings.model_dump_json(indent=2) + "\n")

    # -- layouts --------------------------------------------------------

    def layout(self, user: str, project: str) -> ProjectLayout | None:
        """None when there is no layout, and also when the file is too large
        or does not parse: the shell then opens the default layout (RF4).
        A bad file is logged with its name, and left as it is."""
        path = self._layout_path(user, project)
        if not path.is_file():
            return None
        shown = self._shown(user, LAYOUTS_DIR, f"{project}.json")
        if path.stat().st_size > LAYOUT_MAX_BYTES:
            log.warning("%s is larger than %d bytes; the default layout opens", shown, LAYOUT_MAX_BYTES)
            return None
        try:
            return ProjectLayout.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, UnicodeDecodeError) as exc:
            log.warning("%s is not a valid layout (%s); the default layout opens", shown, _first_error(exc))
            return None

    def save_layout(self, user: str, project: str, layout: ProjectLayout) -> None:
        text = layout.model_dump_json() + "\n"
        size = len(text.encode("utf-8"))
        if size > LAYOUT_MAX_BYTES:
            raise PathError(
                "layout_too_large", f"The layout is {size} bytes; the limit is {LAYOUT_MAX_BYTES} bytes"
            )
        _write_atomic(self._layout_path(user, project), text)

    def delete_layout(self, user: str, project: str) -> None:
        self._layout_path(user, project).unlink(missing_ok=True)

    # -- the app-wide Assistant memory (TASK-048, moved by R1) -----------

    def read_memory(self, user: str) -> str:
        path = self._path(user, MEMORY_FILE)
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def write_memory(self, user: str, text: str) -> None:
        self._refuse_secret(text)
        _write_atomic(
            self._path(user, MEMORY_FILE), text if text.endswith("\n") or not text else text + "\n"
        )

    def append_memory(self, user: str, fact: str) -> None:
        self._refuse_secret(fact)
        current = self.read_memory(user) or f"{MEMORY_HEADING_APP}\n\n"
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        line, _ = memory_line(fact, today)
        self.write_memory(user, current.rstrip("\n") + "\n" + line + "\n")

    def remove_memory(self, user: str, fact: str) -> str | None:
        """The removed bullet's text, or None when no bullet matched."""
        text, removed = remove_fact(self.read_memory(user), fact)
        if removed is not None:
            self.write_memory(user, text)
        return removed

    def _refuse_secret(self, text: str) -> None:
        if self._config.contains_secret(text):
            raise PathError("invalid_name", "Memory may not hold an API key")

    # -- across users ---------------------------------------------------

    def users(self) -> list[str]:
        """The ids of the real folders in `config/users/` whose name is one
        safe name, sorted. A link or a file there is not a user."""
        if not self.root.is_dir():
            return []
        found: list[str] = []
        for entry in sorted(self.root.iterdir(), key=lambda path: path.name):
            try:
                validate_segment(entry.name)
            except PathError:
                continue
            if entry.is_dir() and not entry.is_symlink():
                found.append(entry.name)
        return found

    def users_of_model(self, label: str) -> list[str]:
        """The users whose Assistant runs on `label` (RF5). A user whose
        settings do not parse is skipped and logged: one broken file must
        not stop a model delete."""
        using: list[str] = []
        for user in self.users():
            try:
                if self.settings(user).assistant_model == label:
                    using.append(user)
            except PathError as exc:
                log.warning("the model check skipped user %s: %s", user, exc.message)
        return using

    def rename_project(self, old: str, new: str) -> None:
        """Every user: the pin of `old` becomes `new`, in its place, and the
        layout file moves with it. This follows a rename that has happened
        already, so an error for one user (a disk error, or a `PathError`
        from a link in the user's folder) is logged and the other users are
        still done. A list of users that cannot be read is logged too."""
        validate_project_id(old)
        validate_project_id(new)
        try:
            users = self.users()
        except OSError:
            log.exception("the pins and layouts did not follow %s to %s: no list of users", old, new)
            return
        for user in users:
            try:
                self._repin(user, old, new)
                source = self._layout_path(user, old)
                if source.is_file():
                    replace_with_retry(source, self._layout_path(user, new))
            except (OSError, PathError):
                log.exception("the pin and layout of user %s did not follow %s to %s", user, old, new)

    def forget_project(self, project: str) -> None:
        """Every user: unpin `project` and delete its layout. As
        `rename_project`, an error for one user is logged."""
        validate_project_id(project)
        try:
            users = self.users()
        except OSError:
            log.exception("the pins and layouts were not removed for %s: no list of users", project)
            return
        for user in users:
            try:
                self._repin(user, project, None)
                self.delete_layout(user, project)
            except (OSError, PathError):
                log.exception("the pin and layout of user %s were not removed for %s", user, project)

    def _repin(self, user: str, old: str, new: str | None) -> None:
        """Replace the pin `old` with `new`, or remove it when `new` is
        None. A user whose settings do not parse keeps the file as it is."""
        try:
            current = self.settings(user)
        except PathError as exc:
            log.warning("the pins of user %s were not changed: %s", user, exc.message)
            return
        if old not in current.pins:
            return
        if new is None:
            pins = [pin for pin in current.pins if pin != old]
        else:
            pins = list(dict.fromkeys(new if pin == old else pin for pin in current.pins))
        self.save_settings(user, current.model_copy(update={"pins": pins}))
