from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, ValidationError
from pydantic.json_schema import SkipJsonSchema

from wocai.store.confined import replace_with_retry, temp_name_for
from wocai.store.paths import PathError

APP_FILE = "app.json"
COPILOT_MODEL_MAX_CHARS = 100
"""The longest Copilot model name (`--model`), for an agent and for the
Assistant alike."""


def _model_text(value: str) -> str:
    """A Copilot model name is one argument of `--model` (ruling R34, F9): a
    text that starts with "-" would be read as a flag of its own, and a
    space or another whitespace character makes no model name."""
    if value.startswith("-") or any(char.isspace() for char in value):
        raise ValueError(
            'A Copilot model name cannot start with "-" or hold a space; '
            "Wocai gives it to Copilot CLI as the value of --model."
        )
    return value


CopilotModel = Annotated[str, Field(max_length=COPILOT_MODEL_MAX_CHARS), AfterValidator(_model_text)]
"""The type of each Copilot model field: an agent's, the default of the
agents and the Assistant's."""


class Defaults(BaseModel):
    """App-level rails (SPEC §11) and the Copilot settings (copilot-local
    design §9.1). `agent.json` may override the model and the stage time
    limit of its agent.

    `copilot_path` is the program that starts Copilot CLI (None: `copilot`
    on PATH); `WOCAI_COPILOT_COMMAND` comes before it (ruling R5).
    `agent_model` is the Copilot model of a stage whose agent names none,
    and `assistant_model` the Copilot model of an Assistant turn (free
    text; None: Copilot's own default). `stage_time_limit_minutes` is the
    time limit of one stage attempt (§8.2), `turn_time_limit_minutes` the
    time limit of one turn (§8.3). Every set rail is bounded (security
    M-5): a zero or negative rail is a rail that lies — a timeout of 0
    kills every script "after the time limit" — so the API refuses it with
    the field named. There is no memory cap: Windows has no `setrlimit`
    (§8.2). A key that is not a field here is refused (`extra="forbid"`).
    """

    model_config = ConfigDict(extra="forbid")

    sandbox: SkipJsonSchema[StrictBool | None] = Field(default=None, exclude=True)
    """The mode of Copilot (SPEC §5): None (the key is not in the file) and
    true are sandbox mode; false is mode off, temporary, for tests only
    (TASK-094 deletes the key). The app reads it one time, when it starts
    (`sandbox_mode`). Only a hand edit of `app.json` sets it: the API never
    gives it (`exclude`) and its schema does not name it
    (`SkipJsonSchema`), a PUT that carries it is refused, and
    `save_app_settings` keeps what the file holds."""
    copilot_path: str | None = None
    agent_model: CopilotModel | None = None
    assistant_model: CopilotModel | None = None
    stage_time_limit_minutes: int = Field(default=20, gt=0, le=600)
    turn_time_limit_minutes: int = Field(default=15, gt=0, le=120)
    script_timeout_s: int = Field(default=120, gt=0)
    script_output_cap_bytes: int = Field(default=65_536, gt=0)
    # SPEC §7: history is app-managed and capped — it is not a git replacement.
    history_max_entries: int = Field(default=2000, gt=0)
    history_max_bytes: int = Field(default=268_435_456, gt=0)
    """Blob bytes per project (256 MiB) before the oldest entries are pruned."""
    history_blob_cap_bytes: int = Field(default=8_388_608, gt=0)
    """One file's before-content captured through apply (8 MiB). A bigger
    file is still written; its entry is recorded as not reversible."""
    history_mirror_cap_bytes: int = Field(default=1_048_576, gt=0)
    """One file's last-known copy kept for the watcher (1 MiB). A bigger
    file's disk edit is recorded with a hash only, not reversible."""


class AppSettings(BaseModel):
    """Settings shared by all users (SPEC §9), the Copilot settings
    included (copilot-local design §9.1)."""

    model_config = ConfigDict(extra="forbid")

    version: int = 1
    defaults: Defaults = Field(default_factory=Defaults)


def _write_atomic(target: Path, text: str) -> None:
    """Same tmp-then-replace discipline as canvas.json, same reason.

    The temp file sits beside the target so the replace is a same-filesystem
    rename (`replace_with_retry`: Windows refuses it for a short time while
    another program holds the target open). A reader never observes a
    half-written config. Its name has one
    fixed length (`temp_name_for`), so a target may use the whole name
    limit: `layouts/<project>.json` of a project id of 250 characters.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / temp_name_for(target.name)
    tmp.write_text(text, encoding="utf-8", newline="\n")
    replace_with_retry(tmp, target)


class ConfigStore:
    """App config in the config folder: the app settings.

    Deliberately NOT routed through `ProjectStore.apply`. Config is not
    project state: a project folder is portable (SPEC §3), and `apply`
    writes inside a project root, appends a history entry and broadcasts a
    canvas event, none of which is meaningful here.
    """

    def __init__(self, config_root: Path) -> None:
        self.config_root = config_root

    def app_settings(self) -> AppSettings:
        """The settings of `app.json`, or the defaults when it is not there.

        A file that does not parse, or that holds a value or a key that the
        app does not accept, is an `invalid_config` error that names the
        file and the field. It is never read as the defaults: a save over
        it would lose what the user set."""
        path = self.config_root / APP_FILE
        if not path.is_file():
            return AppSettings()
        try:
            return AppSettings.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, UnicodeDecodeError) as exc:
            if isinstance(exc, UnicodeDecodeError):
                problem = "not UTF-8 text"
            else:
                first = exc.errors()[0]
                location = ".".join(str(part) for part in first["loc"])
                problem = f"{location}: {first['msg']}" if location else first["msg"]
            raise PathError(
                "invalid_config",
                f"{APP_FILE} is not valid app settings ({problem}). Correct the file or delete it.",
                detail=problem,
            ) from exc

    def sandbox_mode(self) -> bool:
        """True unless `app.json` has `"sandbox": false` (`Defaults.sandbox`)."""
        return self.app_settings().defaults.sandbox is not False

    def save_app_settings(self, settings: AppSettings) -> None:
        """Write `settings` to `app.json`. The `sandbox` key stays as the
        file holds it: a save never adds, changes or removes it. A file that
        is not valid now raises `invalid_config`: the key it holds is not
        known, so the file must be corrected first."""
        held = self.app_settings().defaults.sandbox
        data = settings.model_dump(mode="json")
        if held is not None:
            data["defaults"] = {"sandbox": held, **data["defaults"]}
        _write_atomic(self.config_root / APP_FILE, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
