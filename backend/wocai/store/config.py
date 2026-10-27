from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from wocai.store.confined import replace_with_retry, temp_name_for
from wocai.store.keyscan import KeyScanner
from wocai.store.paths import PathError, resolve_in_project, validate_segment

MODELS_FILE = "models.json"
APP_FILE = "app.json"
MEMORY_HEADING_APP = "# Assistant memory (app-wide)"
MEMORY_FACT_CAP = 500
MIN_API_KEY_LENGTH = 16
"""A key this short redacts far too eagerly (Phase 8B fix round 1, F3): a
one-character placeholder like the test fixtures used to use would turn
`redact()` into "replace every occurrence of that character" over every
tool result and log line. Refused at `save_model` for an inline key, and
at `resolve_key` for a key from any source (an inline key, a key file, a
hand-edited models.json), named in the message — so no short key is ever
used or given to the redactor."""
MIN_REDACTED_PREFIX = 8
"""The shortest start of a key that `redactor()` replaces at the end of a
text: the worker's output cap can cut a key in the middle, and the app never
sees the rest. Shorter starts are too common to call part of a key."""
REASONING_EFFORT_PATTERN = r"^[a-z]{1,16}$"
"""One short lowercase word (SPEC §8). The value is sent to the provider as
it is, so the pattern keeps anything else out of the request."""


def memory_line(fact: str, today: str) -> tuple[str, str]:
    """One bullet: dated, one line, capped. The parser is "lines that start
    with '- '", so a human may edit freely. Returns the bullet and the
    flattened fact it holds, so a caller that reports the fact never has to
    know the width of the prefix."""
    flat = " ".join(fact.split())[:MEMORY_FACT_CAP]
    return f"- {today}: {flat}", flat


def remove_fact(text: str, needle: str) -> tuple[str, str | None]:
    """Drop the first bullet whose text contains `needle`, case-insensitive.
    Returns the new text and the removed bullet's text (without its "- "),
    or `None` when no bullet matched."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("- ") and needle.casefold() in line.casefold():
            del lines[i]
            return "\n".join(lines).rstrip("\n") + "\n", line[2:]
    return text, None


class Prices(BaseModel):
    """What a model costs, in US dollars per million tokens (Phase 9, R3).
    The frontend calculates the cost of a run or a turn from its token
    counts and these prices when it shows the cost. No cost is stored, and a
    budget stays in tokens."""

    input: float = Field(ge=0, allow_inf_nan=False)
    """Per million prompt tokens that the provider did not serve from cache."""
    cached_input: float | None = Field(None, ge=0, allow_inf_nan=False)
    """Per million prompt tokens served from cache. None: the input price."""
    output: float = Field(ge=0, allow_inf_nan=False)
    """Per million completion tokens."""


class ModelEntry(BaseModel):
    """One configured model. Lives ONLY in /data/config, never in a project.

    Exactly one key source: `api_key` inline, or `api_key_file` naming a file
    beside this one in the config folder. The file form exists because a key
    already on disk (this repo's own `config/zai.key`) should not have to be
    copy-pasted through a browser to be used.
    """

    label: str
    base_url: str
    model: str
    api_key: str | None = None
    api_key_file: str | None = None
    temperature: float = Field(0.2, allow_inf_nan=False)
    max_tokens: int = 4096
    context_window: int | None = Field(None, ge=1024)
    """The model's context size, in tokens (R12). Empty (the default) means
    unknown; the masking rails then use a flat trigger instead of a share of
    this number."""
    prices: Prices | None = None
    """Optional (R3). With no prices, the cost shows "—"."""
    send_reasoning: bool = False
    """Send the model's reasoning back in each request (SPEC §5, §8; CR-014).
    Off: the field `reasoning_content` is never sent."""
    reasoning_effort: str | None = Field(None, pattern=REASONING_EFFORT_PATTERN)
    """One short lowercase word, sent to the provider as it is. None: nothing
    is sent."""


class ModelView(BaseModel):
    """What the frontend may see: everything except the key, and no fragment of it.

    SPEC §8 says keys are "masked in the UI and never sent to the frontend".
    A conventional last-4 hint would still put four real characters on the
    wire for no functional gain — the UI only needs to know whether a key is
    set and where it came from, so that is all this carries.
    """

    label: str
    base_url: str
    model: str
    key_set: bool
    key_file: str | None
    temperature: float
    max_tokens: int
    context_window: int | None
    prices: Prices | None
    send_reasoning: bool
    reasoning_effort: str | None


class Masking(BaseModel):
    """The masking rails (R12). The tool loop reads these to find out when to
    clear old tool results from a request sent to the model.

    An `app.json` written before this field existed loads these values
    through the pydantic default below — not through a legacy path.
    """

    enabled: bool = True
    trigger_ratio: float = Field(0.6, gt=0, le=0.95)
    keep_recent: int = Field(5, ge=1)
    min_clear_tokens: int = Field(20000, ge=0)


class Compaction(BaseModel):
    """The compaction rails (Pass 7). The tool loop reads these to find out when
    to replace old messages of a request with a model-written summary.

    An `app.json` with no `compaction` key gets these values through the
    pydantic default on `Defaults.compaction`. The rule that `trigger_ratio`
    is at least the masking trigger is a check at save
    (`Defaults.compaction_conflict`), not a rule at load: Settings must open
    on a file that breaks it, to fix it.
    """

    enabled: bool = True
    trigger_ratio: float = Field(0.8, gt=0, le=0.95)
    keep_recent: int = Field(4, ge=1)
    max_per_attempt: int = Field(3, ge=1, le=20)


class Defaults(BaseModel):
    """App-level rails (SPEC §11). `agent.json` may override the first two.

    The two loop rails are off by default: `None` is "no limit", so a stage
    ends only through finish_stage, fail_stage, a model error or a cancel.
    A number is a real cap. Every set rail is bounded (security M-5): a
    zero or negative rail is a rail that lies — a timeout of 0 kills every
    script "after the time limit", a negative budget ends every stage at
    its first check — so the API refuses it with the field named. The
    memory cap alone accepts 0, which `_memory_cap_hook` documents as
    "no cap".
    """

    stage_token_budget: int | None = Field(default=None, gt=0)
    max_iterations: int | None = Field(default=None, gt=0)
    script_timeout_s: int = Field(default=120, gt=0)
    script_memory_cap_mb: int = Field(default=1024, ge=0)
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
    masking: Masking = Field(default_factory=Masking)
    """The rails for clearing old tool results out of a request (R12)."""
    compaction: Compaction = Field(default_factory=Compaction)
    """The rails for replacing old messages with a summary (Pass 7)."""

    def compaction_conflict(self) -> str | None:
        """The reason these rails cannot be saved, or None. Compaction must
        not start before masking, so its trigger is at least the masking
        trigger. The text names both fields and never the values."""
        if self.compaction.trigger_ratio < self.masking.trigger_ratio:
            return "compaction.trigger_ratio must be at least masking.trigger_ratio"
        return None


class AppSettings(BaseModel):
    """Settings shared by all users (SPEC §9). The Assistant's model is a
    setting of each user (`UserSettings.assistant_model`, R2)."""

    version: int = 1
    defaults: Defaults = Field(default_factory=Defaults)


class ModelFile(BaseModel):
    version: int = 1
    models: list[ModelEntry] = Field(default_factory=list)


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
    # Owner-only before the rename (security M-7): models.json may hold an
    # inline key, and the container's umask would leave it world-readable
    # on a Linux host's bind mount. Config files only; project files keep
    # the umask, they are the user's own portable folder.
    os.chmod(tmp, 0o600)
    replace_with_retry(tmp, target)


class ConfigStore:
    """App config on /data/config: the model registry and app settings.

    Deliberately NOT routed through `ProjectStore.apply`. Two reasons, both
    load-bearing:

    1. Config is not project state. A project folder is portable and carries
       no secrets (SPEC §3/§8); `apply` writes inside a project root and
       broadcasts a canvas event, neither of which is meaningful here.
    2. Phase 4 appends a history entry — with before-content blobs — inside
       `apply`. Routing an API key through that would write the key into
       `history/` inside a project folder. This class is why that cannot
       happen by construction rather than by remembering not to.
    """

    def __init__(self, config_root: Path) -> None:
        self.config_root = config_root

    # -- models -------------------------------------------------------

    def _models_path(self) -> Path:
        return self.config_root / MODELS_FILE

    def _read_models(self) -> ModelFile:
        path = self._models_path()
        if not path.is_file():
            return ModelFile()
        # A file that cannot be read, or is not UTF-8, is the same case as
        # one that is not valid: every caller that handles a broken
        # models.json (the export's key scan fails closed) handles it too.
        try:
            return ModelFile.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, UnicodeDecodeError, OSError) as exc:
            raise PathError("not_found", f"{MODELS_FILE} is not valid model config") from exc

    def list_models(self) -> list[ModelView]:
        return [_view(entry) for entry in self._read_models().models]

    def entry(self, label: str) -> ModelEntry:
        for entry in self._read_models().models:
            if entry.label == label:
                return entry
        raise PathError("not_found", f"No model labelled {label!r}")

    def context_window(self, label: str) -> int | None:
        """The context window of the entry `label`, or None when the entry
        sets none or no longer exists (Phase 8D). The masking trigger then
        uses its flat value: a lookup for masking never fails a stage or a
        turn."""
        for entry in self._read_models().models:
            if entry.label == label:
                return entry.context_window
        return None

    def view(self, label: str) -> ModelView:
        return _view(self.entry(label))

    def save_model(self, entry: ModelEntry) -> None:
        _validate_entry(entry)
        current = self._read_models()
        current.models = [m for m in current.models if m.label != entry.label]
        current.models.append(entry)
        current.models.sort(key=lambda m: m.label)
        _write_atomic(self._models_path(), current.model_dump_json(indent=2) + "\n")

    def delete_model(self, label: str) -> None:
        current = self._read_models()
        remaining = [m for m in current.models if m.label != label]
        if len(remaining) == len(current.models):
            raise PathError("not_found", f"No model labelled {label!r}")
        current.models = remaining
        _write_atomic(self._models_path(), current.model_dump_json(indent=2) + "\n")

    def resolve_key(self, entry: ModelEntry) -> str:
        """The one place a secret is read. Never log, echo or return the result."""
        return _long_enough(entry, self._read_key(entry))

    def _read_key(self, entry: ModelEntry) -> str:
        if entry.api_key:
            return entry.api_key
        if not entry.api_key_file:
            # `save_model` validates, but `models.json` is meant to be
            # hand-edited (that is why api_key_file exists at all), so a file
            # that never went through `save_model` reaches here. A bare assert
            # would surface as a 500 with no name in it.
            raise PathError(
                "invalid_name",
                f"Model {entry.label!r} has no key source — set api_key or "
                "api_key_file in models.json",
            )
        # Resolved containment, not just the name check `_validate_entry`
        # already did. `validate_segment` rejects separators and "..", so this
        # is belt-and-braces — but the belt is what stops a symlink placed in
        # config/ from pointing at /etc/shadow and being read as a key. Reuses
        # the project store's own resolver so there is one confinement
        # implementation in the codebase, not two.
        path = resolve_in_project(self.config_root, entry.api_key_file)
        if not path.is_file():
            raise PathError(
                "not_found",
                f"Key file {entry.api_key_file!r} is not in the config folder",
            )
        key = path.read_text(encoding="utf-8").strip()
        if not key:
            # Naming the file is safe; quoting its content never is.
            raise PathError("invalid_name", f"Key file {entry.api_key_file!r} is empty")
        return key

    # -- app settings -------------------------------------------------

    def app_settings(self) -> AppSettings:
        path = self.config_root / APP_FILE
        if not path.is_file():
            return AppSettings()
        try:
            return AppSettings.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise PathError("not_found", f"{APP_FILE} is not valid app settings") from exc

    def save_app_settings(self, settings: AppSettings) -> None:
        _write_atomic(self.config_root / APP_FILE, settings.model_dump_json(indent=2) + "\n")

    def _keys(self) -> list[str]:
        keys = []
        for model in self._read_models().models:
            try:
                key = self.resolve_key(model)
            except PathError:
                continue
            if key:
                keys.append(key)
        return keys

    def contains_secret(self, text: str) -> bool:
        """True when `text` holds any configured key. The keys are resolved
        here and compared here; nothing but a bool leaves."""
        return any(key in text for key in self._keys())

    def key_scanner(self) -> KeyScanner:
        """A scanner for the configured keys, for streamed bytes (Pass 5,
        M3). It holds inline keys and `api_key_file` keys. A `models.json`
        that cannot be read, is not UTF-8 or does not parse raises
        `PathError`: the scan fails closed."""
        return KeyScanner(self._keys())

    def redactor(self) -> Callable[[str], str]:
        """A function that replaces every currently configured key with
        `[redacted]`, longest first so one key is never a partial match
        inside another. A start of a key (`MIN_REDACTED_PREFIX` characters
        or more) at the very end of the text is replaced too: that is a key
        an output cap cut in the middle.

        The keys are resolved once, here — not on every call the returned
        function makes (Phase 8B fix round 1, F4: `run_loop` calls this once
        per stage or per Assistant turn and reuses the result for every tool
        result and log line in it, instead of re-reading `models.json` and
        every key file on each one)."""
        keys = sorted(self._keys(), key=len, reverse=True)

        def redact(text: str) -> str:
            for key in keys:
                text = text.replace(key, "[redacted]")
            for key in keys:
                for length in range(len(key) - 1, MIN_REDACTED_PREFIX - 1, -1):
                    if text.endswith(key[:length]):
                        return text[: len(text) - length] + "[redacted]"
            return text

        return redact


def _view(entry: ModelEntry) -> ModelView:
    return ModelView(
        label=entry.label,
        base_url=entry.base_url,
        model=entry.model,
        key_set=bool(entry.api_key or entry.api_key_file),
        key_file=entry.api_key_file,
        temperature=entry.temperature,
        max_tokens=entry.max_tokens,
        context_window=entry.context_window,
        prices=entry.prices,
        send_reasoning=entry.send_reasoning,
        reasoning_effort=entry.reasoning_effort,
    )


def _validate_base_url(url: str) -> None:
    """A base URL is scheme, host, optional port and path — nothing else.

    `ModelView` shows the URL verbatim in Settings and in the model list the
    Assistant's prompt names, so a token put into it (some providers accept
    `?key=`) would be displayed like any other text (BUG-025). A query, a
    fragment or user-info is therefore refused, and the message says where
    the key belongs instead.
    """
    try:
        parts = urlsplit(url)
        # Both parse lazily and raise on a malformed netloc: an unclosed
        # "[::1", a port that is not a number or out of range.
        hostname, _ = parts.hostname, parts.port
    except ValueError:
        raise PathError(
            "invalid_base_url",
            "A model's base URL is not a valid URL — check the host and the port",
        ) from None
    if parts.scheme not in ("http", "https") or not hostname:
        raise PathError(
            "invalid_base_url", "A model's base URL must be http:// or https:// and name a host"
        )
    if "?" in url or "#" in url:
        raise PathError(
            "invalid_base_url",
            "A model's base URL may not carry a query string or a fragment (the part "
            "after '?' or '#') — it is shown in Settings; put a key in the key field",
        )
    if "@" in parts.netloc:
        raise PathError(
            "invalid_base_url",
            "A model's base URL may not carry a user name or password (the part before "
            "'@') — it is shown in Settings; put a key in the key field",
        )


def _long_enough(entry: ModelEntry, key: str) -> str:
    if len(key) < MIN_API_KEY_LENGTH:
        # Naming the model and its source is safe; quoting the key never is.
        source = f"key file {entry.api_key_file!r}" if entry.api_key_file else "inline key"
        raise PathError(
            "invalid_name",
            f"The {source} of model {entry.label!r} is too short: an API key must have "
            f"at least {MIN_API_KEY_LENGTH} characters",
        )
    return key


def _validate_entry(entry: ModelEntry) -> None:
    validate_segment(entry.label)
    if bool(entry.api_key) == bool(entry.api_key_file):
        raise PathError(
            "invalid_name",
            "A model needs exactly one key source: an inline key or a key file",
        )
    if entry.api_key is not None and len(entry.api_key) < MIN_API_KEY_LENGTH:
        raise PathError(
            "invalid_name", f"An API key must have at least {MIN_API_KEY_LENGTH} characters"
        )
    if entry.api_key_file is not None:
        # A single filename in the config folder — never a path, never a
        # traversal. validate_segment rejects separators, "..", and every name
        # illegal on Windows, so this closes the whole class at once.
        validate_segment(entry.api_key_file)
    _validate_base_url(entry.base_url)
    if entry.max_tokens <= 0:
        raise PathError("invalid_name", "max_tokens must be positive")
