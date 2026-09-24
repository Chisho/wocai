# Wocai Phase 2 (Runtime) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A real agent runs a multi-stage workflow against a real model,
self-recovers from a crashing script, and its outputs appear on the canvas.

**Architecture:** Three new packages behind the Phase 1 seams.
`wocai.models` owns the provider contract and the single OpenAI-compatible
adapter; `wocai.runtime` owns the tool loop, the agent toolset, the script
executor and run orchestration; `wocai.store.config` owns app-level config on
`/data/config`. The runtime never touches disk directly — every file it writes
goes through `ProjectStore.apply` with `Author(kind="agent_run")`, so Phase 4's
history hooks in at the same single point Phase 1 left marked. The only process
that writes outside the store is the script executor, and only what the user's
own script writes inside the run folder.

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, httpx (now a runtime
dependency, not just a test one), asyncio subprocess, pytest, pytest-asyncio ·
React 19, TypeScript, React Flow 11, Zustand 5, vitest · Docker Compose (dev).

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) — authoritative. Sections
governing this phase: §5 (execution model), §8 (model manager), §11 (safety
rails), §12 (error handling), §13 (testing), §15 (build order). Supporting
context: [`.docs/architecture.md`](../architecture.md),
[`.docs/plans/phase-1-skeleton.md`](phase-1-skeleton.md),
[`.docs/plans/phase-1-exit-test.md`](phase-1-exit-test.md),
`.claude/rules/rules.md`.

**Delivers:** TASK-008, TASK-014 … TASK-025 from [`.docs/todo.md`](../todo.md).

---

## Global Constraints

- **No git in this repository, ever.** Tasks end with a *checkpoint* (run the
  full suite), never a commit. Do not run `git init`, `git add` or `git commit`.
- **The container is the source of truth for test results.**
  `docker compose -f docker-compose.dev.yml run --rm backend pytest`. A host
  run on Windows is a convenience; three tests in this plan are posix-only and
  skip there by design.
- **`wocai.store` and `wocai.runtime.executor` are the only modules that may
  call `open()`, `pathlib` write methods, `os.replace`, `shutil` or `os.mkdir`.**
  The executor's exception is narrow: it spawns a subprocess whose *cwd* is a
  run folder — it writes nothing itself. Any such call in `runtime/loop.py`,
  `runtime/tools.py`, `runtime/runs.py`, `models/` or `api/` is a defect.
  Tests may use `tmp_path` freely.
- **Every mutating route takes `author: Author = Depends(current_author)` and
  passes it to `store.apply`.** No exceptions. `backend/tests/test_api.py`
  asserts this by introspection and pins the route count in
  `MUTATING_ROUTE_COUNT` — **update that constant in the same task that adds a
  route**, or the suite fails with a message telling you so.
- **Runtime writes carry `Author(kind="agent_run", id=<run-id>)`.** User-driven
  writes (agent settings, model config) carry the default `Author()`. This is
  what makes SPEC §7's "undoability follows the author, not the location"
  implementable in Phase 4 without revisiting Phase 2 code.
- **No secret ever leaves the backend.** No API route returns a key or any part
  of one. No log line, error message, exception, run report or test fixture
  contains one. `config/zai.key` exists on this machine and is real — never
  read it into a shell, never echo it, never paste it into a report.
- **No secret ever enters a project folder.** `/data/config` holds keys;
  `/data/projects` never does.
- **A crashing script is a tool result, not a run failure** (SPEC §5). The
  traceback goes back into the loop. A run fails only on explicit `fail_stage`,
  an exhausted budget or iteration limit, or infrastructure breakage.
- **No automated test may spend a real token.** Adapter tests run against a
  mock OpenAI-compatible ASGI app; loop and run tests run against an in-process
  scripted fake. The one live call in this plan is Task 17's manual smoke,
  invoked explicitly by a human.
- **Stage folders keep gap numbering** (`10-`, `20-`, `30-`).
- **`{{TODO: ...}}` is reserved project vocabulary** meaning "stop and ask the
  user". Never write that marker into a generated file or a plan artifact.
- **Paths in API calls travel as query parameters** (`?path=...`), never as
  path segments.
- Error responses use the Phase 1 envelope: `{"error": {"code", "message",
  "detail"}}`. This phase adds five codes to the existing six:
  `out_of_scope`, `model_not_configured`, `model_in_use`, `run_in_progress`,
  `upstream_not_produced`. Register each in `main.py`'s `_STATUS_FOR_CODE` in
  the task that first raises it, or it silently becomes a 400.
- **Every timestamp is UTC, ISO-8601, `Z`-suffixed**, and run ids come from
  UTC too. A project folder travels between machines (SPEC §3); local time in
  a run report would make the trail lie after the trip.
- **Tool paths are project-relative**, the same convention every API route
  uses. A script's own cwd is its run folder, so scripts see run-relative
  paths — the tool guidance says so explicitly, because that mismatch is the
  one an agent will otherwise trip on.
- **Run ids are `YYYYMMDD-HHMMSS`**, with `-2`, `-3` … appended on a
  same-second collision. They are folder names, so they pass
  `validate_segment` unchanged.

---

## File Structure

**Backend — new files under `backend/wocai/`**

| File | Responsibility |
|---|---|
| `store/config.py` | `ConfigStore`: `models.json` + `app.json` on `/data/config`, atomic writes, masked views. Never goes through `apply()` — config is not project state and must never reach a history blob. |
| `models/__init__.py` | empty package marker |
| `models/types.py` | provider-neutral contract: `Message`, `ToolSpec`, `ToolCall`, `Usage`, `ChatResponse`, `ModelError`, `ModelAdapter` Protocol |
| `models/openai_compat.py` | the one v1 adapter: `/chat/completions`, tool calling, bounded retry/backoff |
| `models/manager.py` | `ModelManager`: label → adapter, `test_connection` |
| `runtime/__init__.py` | empty package marker |
| `runtime/executor.py` | `ScriptExecutor`: cwd-locked subprocess, timeout, memory cap, output caps |
| `runtime/scope.py` | `AgentScope`: read/write roots, fail-closed resolution. **The security gate for tool calls.** |
| `runtime/tools.py` | the six tool specs, `ToolResult`, `AgentToolset` |
| `runtime/context.py` | stage context assembly (paths, never inlined content) |
| `runtime/loop.py` | `run_loop`: the shared engine. **Knows nothing about the store** — it emits `LoopEvent`s to an injected observer. Phase 3's Assistant reuses it unchanged. |
| `runtime/wiring.py` | pure resolution of a run's inputs and upstream outputs from a `ProjectView` |
| `runtime/report.py` | run-report section and run.log line formatting — pure string functions |
| `runtime/runs.py` | `RunManager`: stage sequencing, run state, events, resume, cancel |
| `api/config.py` | model registry + app settings routes |
| `api/runs.py` | run start / read / resume / cancel / delete routes |

**Backend — modified files**

| File | Change |
|---|---|
| `pyproject.toml` | `httpx` moves to runtime deps; add a `scripts` extra (pandas, openpyxl, Pillow, pypdf) |
| `settings.py` | no change (roots already env-driven) |
| `main.py` | build `ConfigStore`, `ModelManager`, `ScriptExecutor`, `RunManager`; mount the two new routers; honour `canvas_changed`; emit `run.changed`; register the five new error codes |
| `store/commands.py` | a third handler table plus six new commands (below) |
| `store/store.py` | `FILE_HANDLERS` dispatch, `read_run`/`list_runs`/`agents_using_model` read models, `canvas_changed` plumbing |
| `store/canvas.py` | `data_out` ownership check in `validate_edge` |
| `api/objects.py` | agent settings route; live-run guards on structural mutations |
| `api/__init__.py` | mount `config` and `runs` routers |

**A third handler table.** Phase 1's `apply` does `read_canvas` → handler →
`write_canvas` for every canvas command. A run appends to `run.log` on every
loop iteration; routing that through the canvas path would rewrite
`canvas.json` dozens of times per stage and broadcast a full project view with
each one. Task 6 adds `FILE_HANDLERS: dict[type[Command], Callable[[Path,
Command], CommandResult]]` — commands that hold the project lock and write
files but never load the canvas. `WriteFile` and `DeleteFile` move there too;
they set `canvas_changed=True` only when they created or removed a path, since
that is the only case where a node's derived status can change.

**New store commands** (all in `store/commands.py`, all through `apply`)

| Command | Table | Purpose |
|---|---|---|
| `AppendFile(project, path, text)` | file | run.log lines, run-report.md sections |
| `WriteRunState(project, agent, run_id, state)` | file | atomic `runs/<id>/run.json`; the store owns the serialization and the layout |
| `CreateRunFolder(project, agent, run_id)` | file | the run folder itself |
| `MaterializeOutputs(project, agent, run_id, files)` | canvas | repoint / create Output nodes |
| `DeleteRun(project, agent, run_id)` | canvas | drop a run folder, revert its Output nodes |
| `UpdateAgentSettings(project, agent, model, budgets)` | file | `agent.json` |

**Frontend — new files under `frontend/src/`**

| File | Responsibility |
|---|---|
| `api/runTypes.ts` | `ModelView`, `AppSettings`, `RunView`, `StageState` |
| `settings/Settings.tsx` | model registry screen: add / edit / delete / test, app defaults |
| `settings/ModelForm.tsx` | one model entry's form (key write-only) |
| `runs/RunMonitor.tsx` | active + recent runs, stage progress, token spend |
| `runs/RunReport.tsx` | read a finished run's report and log |
| `inspector/AgentSettings.tsx` | model choice, budget overrides, Run button, run list |
| `store/runStore.ts` | Zustand: runs by id, server state verbatim |

**Frontend — modified files**

| File | Change |
|---|---|
| `api/types.ts` | `WsEvent` union gains `run.changed` |
| `api/client.ts` | config, agent-settings and run calls |
| `api/ws.ts` | route `run.changed` into the run store |
| `store/canvasStore.ts` | per-node run status derived from the run store |
| `canvas/nodes/ObjectNode.tsx` | running glow, failed red, with the cause on hover |
| `inspector/Inspector.tsx` | agent pane gains `AgentSettings` |
| `App.tsx`, `app.css` | settings route, run monitor strip |

---

## Spec deltas — ruled on 2026-09-03, build to the "plan does" column

`Wocai/SPEC.md` is authoritative. Writing this plan surfaced fourteen points
where the spec is silent, ambiguous, or says something this plan cannot
implement literally. All fourteen are logged as CR-002 in
[`.docs/todo.md`](../todo.md), and **the user ruled on all fourteen on
2026-09-03**: delta B takes the declared-outputs-only option, delta L is
approved as written, and the remaining twelve were accepted as planned.

**The executor implements the "plan does" column.** Six of these need a
`Wocai/SPEC.md` amendment (A, B, C, F, H, L); the amendment is written in
Task 17, not opportunistically along the way, and `Wocai/SPEC.md` is not
edited before then.

| # | Point | Spec says | Plan does | Why |
|---|---|---|---|---|
| A | `runs/<id>/run.json` | §3: `canvas.json` is "the only app file" in a project | Adds one app-managed JSON file per run | Run status, per-stage usage and the resume point cannot be derived from file presence alone. Everything a human needs stays in `run-report.md`; `run.json` is the machine copy. **Amendment proposed.** |
| B | Undeclared-but-produced outputs | §5.5: files the agent produced but did not declare "create nodes" | **Departs from the spec, by the user's ruling of 2026-09-03.** Only files the agent declared through `finish_stage` become Output nodes. Everything else the run left behind stays on disk and surfaces in the unplaced-files tray | A stage that writes `v1.py`, `tmp.csv` and three debugging dumps would put five boxes on the canvas per run, and the canvas is the thing being read. Nothing is hidden: the files exist, the report names them, and the tray lists them. **Needs a SPEC.md amendment** (Task 17). |
| C | Runtime-owned files in the run folder | §5: the agent may write anywhere in its run folder | `write_file` refuses `run.json`, `run-report.md`, `run.log` | The agent's report reaches the report through `finish_stage`. Letting it rewrite the trail would let a run edit its own history. |
| D | Who owns an Output node | §2 lists both a `data_out` edge and a `runs/` path | Both must agree: `validate_edge` refuses a `data_out` edge whose Output path is not under the source agent | Today an Output created for agent A can be wired from agent B, and materialization would have to guess. |
| E | Resume | §5: "re-running after a failure resumes from the failed stage" | Re-resolves wiring, allows resume from `failed`, `interrupted` and `cancelled`, appends one report section per attempt | §6 makes the Assistant fix "a bad input or wiring earlier in the chain" and then re-run — that only works if resume re-reads the graph. |
| F | Report headings | §5.4: `## Stage <nn> — <date>` | Adds ` (FAILED)`, ` (CANCELLED)` suffixes and a machine-readable footer line | A report that renders a failed attempt identically to a successful one is not a trail. |
| G | Deleting a run | §7: agent-run files are not undoable; "runs are deleted explicitly" | Run deletion is **not** undoable | It is the escape hatch from an un-undoable thing; making it undoable re-opens the question §7 closed. |
| H | Interrupted runs | §5 names three ways a run ends | Adds a fourth, derived at read time: a `run.json` that says `running` with no live task after a backend restart reads as `interrupted` | "The canvas never lies" — the alternative is a run that claims to be running forever. Never rewritten silently on read. |
| I | Token budget | §5/§11: "per-stage token budget" | Budget = Σ(`prompt_tokens` + `completion_tokens`) over the stage's calls. A provider that reports no usage sets `usage_known: false`; the rail falls back to the iteration limit and the UI shows "unknown" | Prompt tokens are re-billed on every call, so counting them is the honest spend. Showing `0` for an unmetered provider would be the spend counter lying. |
| J | Parallel tool calls | §5 does not say | Dispatched in order; a terminal tool ends the batch and later calls in it are recorded as skipped | Any other rule lets a stage finish and then keep writing files. |
| K | Structural edits during a live run | §5 does not say | Renaming or deleting the agent, its stages or its project while a run is live returns 409 `run_in_progress` | The run holds folder names. Renaming under it produces a run whose report names paths that no longer exist. |
| L | `api_key_file` | §8 lists "API key" only | A model entry takes an inline key **or** the name of a file in `/data/config`. **Approved 2026-09-03** | This machine's key already sits at `config/zai.key`. Pasting it through a browser to satisfy the schema would create a second copy of the secret, which is worse hygiene, not better. **Needs a SPEC.md amendment** (Task 17). |
| M | Tool path convention | §5 does not say | Project-relative everywhere, in every tool | One convention. Scripts see run-relative paths because their cwd is the run folder, and the tool guidance says so. |
| N | Placeholder matching | §2: a placeholder Output "resolves on completion" | A placeholder at `agents/<a>/runs/<name>` resolves against a declared output whose run-relative path is exactly `<name>`; anything in a subfolder gets a new node | `CreateOutput` validates the filename as a single segment, so this is the only shape a placeholder can have today. |

**One behavior this plan states plainly rather than hiding:** an agent's script
runs in-container as the same user as the app (`wocai`, per the Dockerfile), so
a script can read `/data/config` and therefore any API key there. This is SPEC
§11's accepted v1 limitation ("scripts are not further isolated from the
container … Wocai v1 trusts its single user"), and Task 4's executor must not
claim a confinement it does not provide. Per-script isolation is §16 hardening.

---

## Task 1: Config store — model registry and app settings

Delivers TASK-014's backend half. App-level config on `/data/config`, the one
place keys live. This task writes no key-reading code beyond `resolve_key`,
and no route that returns one.

**Files:**
- Create: `backend/wocai/store/config.py`
- Test: `backend/tests/test_config_store.py`

**Interfaces:**
- Consumes: `wocai.store.paths.PathError`, `validate_segment`.
- Produces:
  - `ModelEntry(label, base_url, model, api_key, api_key_file, temperature, max_tokens)`
  - `ModelView(label, base_url, model, key_set, key_file, temperature, max_tokens)`
  - `Defaults(stage_token_budget, max_iterations, script_timeout_s, script_memory_cap_mb, script_output_cap_bytes)`
  - `AppSettings(version, assistant_model, host_projects_path, defaults)`
  - `ConfigStore(config_root)` with `list_models()`, `view(label)`,
    `entry(label)`, `save_model(entry)`, `delete_model(label)`,
    `resolve_key(entry)`, `app_settings()`, `save_app_settings(settings)`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_config_store.py`:

```python
from pathlib import Path

import pytest

from wocai.store.config import AppSettings, ConfigStore, ModelEntry
from wocai.store.paths import PathError

SECRET = "sk-super-secret-value-1234"


@pytest.fixture
def config(tmp_path: Path) -> ConfigStore:
    root = tmp_path / "config"
    root.mkdir()
    return ConfigStore(config_root=root)


def entry(**overrides) -> ModelEntry:
    fields = {
        "label": "glm",
        "base_url": "https://api.example.com/v1",
        "model": "glm-test",
        "api_key": SECRET,
    }
    fields.update(overrides)
    return ModelEntry(**fields)


def test_a_saved_model_comes_back(config):
    config.save_model(entry())
    assert [m.label for m in config.list_models()] == ["glm"]
    assert config.entry("glm").model == "glm-test"


def test_the_view_carries_no_part_of_the_key(config):
    config.save_model(entry())
    view = config.view("glm")
    serialized = view.model_dump_json()
    assert SECRET not in serialized
    # Not even a fragment: a last-4 hint is a leak this app does not need.
    for size in (4, 6, 8):
        assert SECRET[-size:] not in serialized
    assert view.key_set is True
    assert view.key_file is None


def test_a_model_needs_exactly_one_key_source(config):
    with pytest.raises(PathError) as exc:
        config.save_model(entry(api_key=None))
    assert exc.value.code == "invalid_name"
    with pytest.raises(PathError):
        config.save_model(entry(api_key_file="zai.key"))  # both set


def test_a_key_file_is_read_from_config_and_stripped(config, tmp_path):
    (tmp_path / "config" / "zai.key").write_text(SECRET + "\n", encoding="utf-8")
    config.save_model(entry(api_key=None, api_key_file="zai.key"))
    assert config.resolve_key(config.entry("glm")) == SECRET
    view = config.view("glm")
    assert view.key_file == "zai.key" and SECRET not in view.model_dump_json()


@pytest.mark.parametrize("bad", ["../outside.key", "sub/dir.key", "/etc/passwd", ".."])
def test_a_key_file_outside_config_is_refused(config, bad):
    with pytest.raises(PathError):
        config.save_model(entry(api_key=None, api_key_file=bad))


def test_a_missing_key_file_names_itself_without_guessing(config):
    config.save_model(entry(api_key=None, api_key_file="absent.key"))
    with pytest.raises(PathError) as exc:
        config.resolve_key(config.entry("glm"))
    assert exc.value.code == "not_found"
    assert "absent.key" in exc.value.message


def test_an_empty_key_file_is_an_error_not_an_empty_key(config, tmp_path):
    (tmp_path / "config" / "blank.key").write_text("   \n", encoding="utf-8")
    config.save_model(entry(api_key=None, api_key_file="blank.key"))
    with pytest.raises(PathError):
        config.resolve_key(config.entry("glm"))


@pytest.mark.parametrize("bad", ["ftp://x/y", "not-a-url", "file:///etc"])
def test_a_base_url_must_be_http(config, bad):
    with pytest.raises(PathError):
        config.save_model(entry(base_url=bad))


def test_saving_the_same_label_replaces_rather_than_duplicates(config):
    config.save_model(entry())
    config.save_model(entry(model="glm-newer"))
    assert len(config.list_models()) == 1
    assert config.entry("glm").model == "glm-newer"


def test_an_unknown_label_is_not_found(config):
    with pytest.raises(PathError) as exc:
        config.entry("nope")
    assert exc.value.code == "not_found"


def test_deleting_a_model_removes_it(config):
    config.save_model(entry())
    config.delete_model("glm")
    assert config.list_models() == []


def test_app_settings_have_working_defaults_before_any_file_exists(config):
    settings = config.app_settings()
    assert settings.assistant_model is None
    assert settings.defaults.max_iterations > 0
    assert settings.defaults.script_timeout_s > 0


def test_app_settings_round_trip(config):
    config.save_app_settings(AppSettings(assistant_model="glm"))
    assert config.app_settings().assistant_model == "glm"


def test_config_files_land_in_config_root_only(config, tmp_path):
    config.save_model(entry())
    config.save_app_settings(AppSettings())
    written = sorted(p.name for p in (tmp_path / "config").iterdir())
    assert written == ["app.json", "models.json"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_config_store.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.config'`

- [ ] **Step 3: Write the implementation**

`backend/wocai/store/config.py`:

```python
from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from wocai.store.paths import PathError, resolve_in_project, validate_segment

MODELS_FILE = "models.json"
APP_FILE = "app.json"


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
    temperature: float = 0.2
    max_tokens: int = 4096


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


class Defaults(BaseModel):
    """App-level rails (SPEC §11). `agent.json` may override the first two."""

    stage_token_budget: int = 200_000
    max_iterations: int = 40
    script_timeout_s: int = 120
    script_memory_cap_mb: int = 1024
    script_output_cap_bytes: int = 65_536


class AppSettings(BaseModel):
    version: int = 1
    assistant_model: str | None = None
    host_projects_path: str | None = None
    defaults: Defaults = Field(default_factory=Defaults)


class ModelFile(BaseModel):
    version: int = 1
    models: list[ModelEntry] = Field(default_factory=list)


def _write_atomic(target: Path, text: str) -> None:
    """Same tmp-then-replace discipline as canvas.json, same reason.

    The temp file sits beside the target so os.replace is a same-filesystem
    rename. A reader never observes a half-written config.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp"
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, target)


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
        try:
            return ModelFile.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise PathError("not_found", f"{MODELS_FILE} is not valid model config") from exc

    def list_models(self) -> list[ModelView]:
        return [_view(entry) for entry in self._read_models().models]

    def entry(self, label: str) -> ModelEntry:
        for entry in self._read_models().models:
            if entry.label == label:
                return entry
        raise PathError("not_found", f"No model labelled {label!r}")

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
        if entry.api_key:
            return entry.api_key
        assert entry.api_key_file  # _validate_entry guarantees one or the other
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


def _view(entry: ModelEntry) -> ModelView:
    return ModelView(
        label=entry.label,
        base_url=entry.base_url,
        model=entry.model,
        key_set=bool(entry.api_key or entry.api_key_file),
        key_file=entry.api_key_file,
        temperature=entry.temperature,
        max_tokens=entry.max_tokens,
    )


def _validate_entry(entry: ModelEntry) -> None:
    validate_segment(entry.label)
    if bool(entry.api_key) == bool(entry.api_key_file):
        raise PathError(
            "invalid_name",
            "A model needs exactly one key source: an inline key or a key file",
        )
    if entry.api_key_file is not None:
        # A single filename in the config folder — never a path, never a
        # traversal. validate_segment rejects separators, "..", and every name
        # illegal on Windows, so this closes the whole class at once.
        validate_segment(entry.api_key_file)
    if not entry.base_url.startswith(("http://", "https://")):
        raise PathError("invalid_name", "A model's base URL must be http:// or https://")
    if entry.max_tokens <= 0:
        raise PathError("invalid_name", "max_tokens must be positive")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_config_store.py -v`
Expected: PASS.

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: the whole suite green (Phase 1's 179 passed / 1 skipped, plus these).

---

## Task 2: The provider contract and the OpenAI-compatible adapter

Delivers TASK-015. One adapter, behind an interface narrow enough that a native
Anthropic adapter drops in later without the runtime noticing (SPEC §8).

**Read before starting:** SPEC §8 and §12 ("Model calls: bounded retries with
backoff for transient errors (429/5xx); auth failures surface immediately with
a pointer to model settings").

**Files:**
- Create: `backend/wocai/models/__init__.py`, `backend/wocai/models/types.py`,
  `backend/wocai/models/openai_compat.py`, `backend/tests/mock_openai.py`
- Modify: `backend/pyproject.toml`
- Test: `backend/tests/test_model_adapter.py`

**Interfaces:**
- Consumes: nothing from this phase.
- Produces:
  - `ToolSpec(name, description, parameters)`
  - `ToolCall(id, name, arguments: str)` — **arguments is the raw JSON text the
    provider sent**, never a parsed dict. A model that emits malformed
    arguments is making an ordinary mistake it can recover from; parsing here
    would turn that into an infrastructure error. `runtime/tools.py` parses.
  - `Message(role, content, tool_calls, tool_call_id)`
  - `Usage(prompt_tokens, completion_tokens)` with `total` and `+`
  - `ChatResponse(message, usage, usage_reported, finish_reason)`
  - `ModelError(kind, message, attempts)` with `kind` in
    `auth | rate_limited | server | unreachable | bad_response`. There is no
    `retry_exhausted` kind: giving up is not a *cause*, and flattening the
    cause into it would make a run report say "retries exhausted" where it
    should say "the provider was unreachable". Exhaustion is `attempts > 1`
    on the real cause.
  - `ModelAdapter` Protocol: `label: str`, `async complete(messages, tools) -> ChatResponse`.
    **Non-streaming in v1, deliberately.** Phase 3's Assistant adds an optional
    `stream()` to this Protocol; nothing about server-sent events belongs in
    `run_loop`, whose contract is one completed answer per iteration.
  - `OpenAICompatAdapter(...)` implementing it
  - `tests/mock_openai.py`: `MockOpenAI` with `.app`, `.client()`, `.push(status, body)`,
    `.requests`, and the builders `ok_text`, `ok_tool_call`, `usageless`

- [ ] **Step 1: Add httpx as a runtime dependency**

In `backend/pyproject.toml`, move `httpx` out of the dev extra and into
`dependencies`, and add the curated script libraries as an extra. The runtime
calls model providers over HTTP, so httpx is no longer a test-only concern; the
`scripts` extra is what agent-written Python may import (SPEC §9's curated
list), installed in the dev image by Task 4 and carried into the production
image by Phase 5's TASK-041.

```toml
dependencies = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.32",
  "pydantic>=2.9",
  "python-multipart>=0.0.12",
  "httpx>=0.27",
]

[project.optional-dependencies]
dev = ["pytest>=8.3", "pytest-asyncio>=0.24"]
scripts = ["pandas>=2.2", "openpyxl>=3.1", "Pillow>=10.4", "pypdf>=5.0"]
```

- [ ] **Step 2: Write the mock OpenAI-compatible server**

`backend/tests/mock_openai.py` — a test helper, never shipped in the package.
SPEC §13 asks for the adapter to be tested "against a mock OpenAI-compatible
server"; this is that server, in-process over `httpx.ASGITransport` so no
socket, no port and no timing flake.

```python
"""An in-process OpenAI-compatible endpoint for adapter tests.

Deliberately NOT in `wocai/`: nothing that fakes a provider may ship in the
product.

Written as a plain ASGI app with no test-framework coupling, so Phase 5's
Playwright happy path can serve `MockOpenAI().app` under uvicorn on a real
port and point a real model entry at it. A monkeypatched function could not
be served that way, and `ASGITransport` only works in-process.
"""

from __future__ import annotations

from collections import deque

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


def ok_text(content: str, *, prompt: int = 11, completion: int = 7) -> tuple[int, dict]:
    return 200, {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    }


def ok_tool_call(name: str, arguments: str, *, call_id: str = "call_1") -> tuple[int, dict]:
    """`arguments` is a raw JSON *string*, exactly as OpenAI sends it."""
    return 200, {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": name, "arguments": arguments},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 13, "completion_tokens": 5},
    }


def usageless(content: str) -> tuple[int, dict]:
    """A provider that answers without a usage block — Ollama and LM Studio do."""
    return 200, {"choices": [{"message": {"role": "assistant", "content": content}}]}


class MockOpenAI:
    def __init__(self) -> None:
        self.responses: deque[tuple[int, dict]] = deque()
        self.requests: list[dict] = []
        self.app = FastAPI()

        @self.app.post("/chat/completions")
        async def completions(request: Request) -> JSONResponse:  # noqa: ANN202
            self.requests.append(
                {
                    "authorization": request.headers.get("authorization"),
                    "body": await request.json(),
                }
            )
            status, body = self.responses.popleft() if self.responses else ok_text("default")
            return JSONResponse(status_code=status, content=body)

    def push(self, *responses: tuple[int, dict]) -> None:
        self.responses.extend(responses)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://mock"
        )
```

- [ ] **Step 3: Write the failing adapter tests**

`backend/tests/test_model_adapter.py`:

```python
import httpx
import pytest

from tests.mock_openai import MockOpenAI, ok_text, ok_tool_call, usageless
from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import Message, ModelError, ToolSpec

KEY = "sk-do-not-leak-me-9876"

TOOLS = [
    ToolSpec(
        name="read_file",
        description="Read a file",
        parameters={"type": "object", "properties": {"path": {"type": "string"}}},
    )
]


def adapter(mock: MockOpenAI, **overrides) -> OpenAICompatAdapter:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    fields = dict(
        label="glm",
        base_url="http://mock",
        model="glm-test",
        api_key=KEY,
        temperature=0.2,
        max_tokens=256,
        client=mock.client(),
        sleep=sleep,
    )
    fields.update(overrides)
    made = OpenAICompatAdapter(**fields)
    made.slept = slept  # type: ignore[attr-defined]  # test-only handle
    return made


ASK = [Message(role="user", content="go")]


async def test_a_plain_answer_comes_back_with_usage():
    mock = MockOpenAI()
    mock.push(ok_text("hello", prompt=11, completion=7))
    async with mock.client():
        response = await adapter(mock).complete(ASK, TOOLS)
    assert response.message.content == "hello"
    assert response.usage.prompt_tokens == 11
    assert response.usage.completion_tokens == 7
    assert response.usage_reported is True


async def test_a_tool_call_keeps_its_arguments_as_raw_text():
    mock = MockOpenAI()
    mock.push(ok_tool_call("read_file", '{"path": "input.csv"}'))
    response = await adapter(mock).complete(ASK, TOOLS)
    call = response.message.tool_calls[0]
    assert (call.id, call.name) == ("call_1", "read_file")
    assert call.arguments == '{"path": "input.csv"}'


async def test_malformed_tool_arguments_are_passed_through_not_rejected():
    """The model made a recoverable mistake; the loop must get the chance to say so."""
    mock = MockOpenAI()
    mock.push(ok_tool_call("read_file", "{not json"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.message.tool_calls[0].arguments == "{not json"


async def test_the_request_carries_the_key_the_model_and_the_tools():
    mock = MockOpenAI()
    mock.push(ok_text("ok"))
    await adapter(mock).complete(ASK, TOOLS)
    sent = mock.requests[0]
    assert sent["authorization"] == f"Bearer {KEY}"
    assert sent["body"]["model"] == "glm-test"
    assert sent["body"]["temperature"] == 0.2
    assert sent["body"]["max_tokens"] == 256
    assert sent["body"]["tools"][0]["function"]["name"] == "read_file"
    assert sent["body"]["tools"][0]["type"] == "function"


async def test_a_prior_tool_result_is_sent_back_in_wire_shape():
    mock = MockOpenAI()
    mock.push(ok_tool_call("read_file", "{}"))
    first = await adapter(mock).complete(ASK, TOOLS)
    mock.push(ok_text("done"))
    await adapter(mock).complete(
        [*ASK, first.message, Message(role="tool", tool_call_id="call_1", content="a,b\n")],
        TOOLS,
    )
    messages = mock.requests[1]["body"]["messages"]
    assert messages[1]["tool_calls"][0]["function"]["arguments"] == "{}"
    assert messages[2] == {"role": "tool", "tool_call_id": "call_1", "content": "a,b\n"}


async def test_a_429_is_retried_with_growing_backoff_then_succeeds():
    mock = MockOpenAI()
    mock.push((429, {"error": "slow down"}), (429, {"error": "slow down"}), ok_text("finally"))
    made = adapter(mock)
    response = await made.complete(ASK, TOOLS)
    assert response.message.content == "finally"
    assert len(mock.requests) == 3
    assert made.slept == [0.5, 1.0]  # doubling, from backoff_base


async def test_an_auth_failure_surfaces_immediately_and_points_at_settings():
    mock = MockOpenAI()
    mock.push((401, {"error": "bad key"}))
    made = adapter(mock)
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "auth"
    assert "model settings" in exc.value.message.lower()
    assert len(mock.requests) == 1  # never retried
    assert made.slept == []


async def test_repeated_server_errors_keep_the_cause_and_count_the_attempts():
    """Exhaustion is not a cause. The report must say "the provider 503'd", not
    "retries exhausted" — so the kind survives and `attempts` records the rest."""
    mock = MockOpenAI()
    mock.push(*[(503, {"error": "down"})] * 4)
    made = adapter(mock, max_attempts=4)
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "server"
    assert exc.value.attempts == 4
    assert "4 attempts" in exc.value.message
    assert len(mock.requests) == 4


async def test_an_unreachable_provider_is_named_as_such():
    async def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    mock = MockOpenAI()
    made = adapter(
        mock,
        client=httpx.AsyncClient(transport=httpx.MockTransport(refuse), base_url="http://mock"),
        max_attempts=2,
    )
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "unreachable"
    assert exc.value.attempts == 2
    assert "unreachable" in exc.value.message.lower()


@pytest.mark.parametrize(
    "body",
    [{}, {"choices": []}, {"choices": [{}]}, {"choices": [{"message": {"role": "assistant"}}]}],
)
async def test_a_response_that_is_not_a_completion_is_a_bad_response(body):
    """The last case has a message but no content and no tool calls: nothing to act on."""
    mock = MockOpenAI()
    mock.push((200, body))
    with pytest.raises(ModelError) as exc:
        await adapter(mock).complete(ASK, TOOLS)
    assert exc.value.kind == "bad_response"


async def test_a_provider_that_reports_no_usage_says_so_rather_than_claiming_zero():
    mock = MockOpenAI()
    mock.push(usageless("hi"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.usage.total == 0
    assert response.usage_reported is False


@pytest.mark.parametrize("status", [401, 500, 429])
async def test_no_error_ever_quotes_the_key(status):
    mock = MockOpenAI()
    # A hostile provider echoing the key back must not get it into our message.
    mock.push(*[(status, {"error": f"rejected {KEY}"})] * 4)
    with pytest.raises(ModelError) as exc:
        await adapter(mock, max_attempts=4).complete(ASK, TOOLS)
    assert KEY not in str(exc.value)
    assert KEY not in exc.value.message
```

- [ ] **Step 4: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_model_adapter.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.models'`

- [ ] **Step 5: Write `models/types.py`**

`backend/wocai/models/__init__.py`: empty file.

`backend/wocai/models/types.py`:

```python
from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

ErrorKind = Literal[
    "auth",           # the key is wrong or lacks access — never retried
    "rate_limited",   # 429 — retried
    "server",         # 5xx — retried
    "unreachable",    # DNS, TCP, TLS, timeout — retried
    "bad_response",   # 200 with a body that is not a completion — not retried
]
"""Five causes, and no `retry_exhausted`.

Giving up is not a cause. A run report that says "retries exhausted" tells a
human nothing they can act on; "the provider was unreachable, after 4
attempts" tells them to check the network. `ModelError.attempts` carries the
"we tried" part without eating the "why".
"""


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict  # JSON Schema for the tool's arguments


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: str
    """Raw JSON text, exactly as the provider sent it.

    Not a parsed dict, deliberately. A model that emits `{not json` has made
    the same kind of mistake as calling a tool with a bad path — recoverable,
    and the loop must be able to hand it back as a tool error. Parsing here
    would raise inside the adapter and end the run as infrastructure failure.
    """


class Message(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
        )


class ChatResponse(BaseModel):
    message: Message
    usage: Usage = Field(default_factory=Usage)
    usage_reported: bool = True
    """False when the provider sent no usage block (Ollama, LM Studio).

    Carried rather than silently defaulted to zero, because a budget is
    enforced against these numbers: a run that spent tokens it could not count
    must say so in its report instead of reporting a confident 0.
    """
    finish_reason: str | None = None


class ModelError(Exception):
    """A model call that could not produce an answer. Infrastructure, not judgment.

    Contrast with a tool-argument mistake, which is judgment and stays inside
    the loop as a tool result. This ends a run (SPEC §5's third failure cause).
    """

    def __init__(self, kind: ErrorKind, message: str, attempts: int = 1) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.attempts = attempts


class ModelAdapter(Protocol):
    """The one seam between the runtime and any provider.

    Deliberately one method. Everything provider-shaped — auth headers, wire
    format, retries, tool-call encoding — lives behind it, so a native
    Anthropic adapter (SPEC §8, §16) is a new class implementing this and
    nothing in `runtime/` changes.
    """

    label: str

    async def complete(
        self, messages: list[Message], tools: list[ToolSpec]
    ) -> ChatResponse: ...
```

- [ ] **Step 6: Write `models/openai_compat.py`**

```python
from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

import httpx

from wocai.models.types import ChatResponse, Message, ModelError, ToolCall, ToolSpec, Usage

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
AUTH_STATUS = {401, 403}
# Enough of a failing provider's body to diagnose, not enough to fill a log.
BODY_EXCERPT = 300


class OpenAICompatAdapter:
    """The single v1 adapter (SPEC §8): OpenAI-compatible `/chat/completions`.

    Covers GLM (z.AI), OpenAI, OpenRouter, Mistral, Copilot-style endpoints and
    local Ollama / LM Studio. `sleep` is injected so retry tests are instant and
    deterministic rather than actually waiting.
    """

    def __init__(
        self,
        *,
        label: str,
        base_url: str,
        model: str,
        api_key: str,
        temperature: float,
        max_tokens: int,
        client: httpx.AsyncClient,
        max_attempts: int = 4,
        backoff_base: float = 0.5,
        request_timeout: float = 120.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.label = label
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._client = client
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._request_timeout = request_timeout
        self._sleep = sleep

    async def complete(self, messages: list[Message], tools: list[ToolSpec]) -> ChatResponse:
        payload = {
            "model": self._model,
            "messages": [_to_wire(message) for message in messages],
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in tools
            ]

        last: ModelError | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._client.post(
                    self._url,
                    json=payload,
                    # The key travels here and nowhere else. It is never put
                    # into a log line, an exception, or a returned model.
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self._request_timeout,
                )
            except httpx.HTTPError as exc:
                last = ModelError("unreachable", f"{self.label} is unreachable: {exc!s}")
            else:
                if response.status_code in AUTH_STATUS:
                    # Never retried, and surfaced immediately (SPEC §12): a
                    # wrong key does not get better by waiting, and the user
                    # needs to be sent somewhere they can fix it.
                    raise ModelError(
                        "auth",
                        f"{self.label} rejected the API key "
                        f"({response.status_code}) — check the model settings",
                    )
                if response.status_code in RETRYABLE_STATUS:
                    kind = "rate_limited" if response.status_code == 429 else "server"
                    last = ModelError(
                        kind, f"{self.label} returned {response.status_code}"
                    )
                elif response.is_error:
                    raise ModelError(
                        "bad_response",
                        f"{self.label} returned {response.status_code}: "
                        f"{_excerpt(response)}",
                    )
                else:
                    return _parse(self.label, response)

            if attempt < self._max_attempts:
                await self._sleep(self._backoff_base * 2 ** (attempt - 1))

        assert last is not None
        # Keep the cause; add the count. See ErrorKind's note on why there is
        # no `retry_exhausted` kind.
        raise ModelError(
            last.kind,
            f"{last.message} — gave up after {self._max_attempts} attempts",
            attempts=self._max_attempts,
        )


def _excerpt(response: httpx.Response) -> str:
    """A provider's error body, truncated. Our own key is never in it.

    Read from `response.text`, which is the provider's reply — the request
    headers that carry the key are not part of it.
    """
    return response.text[:BODY_EXCERPT]


def _to_wire(message: Message) -> dict:
    wire: dict = {"role": message.role}
    if message.content is not None:
        wire["content"] = message.content
    if message.tool_calls:
        wire["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id is not None:
        wire["tool_call_id"] = message.tool_call_id
    return wire


def _parse(label: str, response: httpx.Response) -> ChatResponse:
    try:
        body = response.json()
    except ValueError as exc:
        raise ModelError("bad_response", f"{label} did not return JSON") from exc

    choices = body.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ModelError("bad_response", f"{label} returned no choices")
    raw = choices[0].get("message")
    if not isinstance(raw, dict):
        raise ModelError("bad_response", f"{label} returned a choice with no message")

    calls = [
        ToolCall(
            id=call.get("id") or f"call_{index}",
            name=call["function"]["name"],
            arguments=call["function"].get("arguments") or "{}",
        )
        for index, call in enumerate(raw.get("tool_calls") or [])
        if isinstance(call, dict) and isinstance(call.get("function"), dict)
    ]
    content = raw.get("content")
    if content is None and not calls:
        # Neither words nor an action: there is nothing the loop can do with
        # this, and pretending otherwise sends an empty turn round again.
        raise ModelError("bad_response", f"{label} returned neither content nor a tool call")

    reported = isinstance(body.get("usage"), dict)
    usage_body = body.get("usage") or {}
    return ChatResponse(
        message=Message(role="assistant", content=content, tool_calls=calls),
        usage=Usage(
            prompt_tokens=int(usage_body.get("prompt_tokens") or 0),
            completion_tokens=int(usage_body.get("completion_tokens") or 0),
        ),
        usage_reported=reported,
        finish_reason=choices[0].get("finish_reason"),
    )
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_model_adapter.py -v`
Expected: PASS.

- [ ] **Step 8: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: green. Rebuild the image first if httpx was not already installed:
`docker compose -f docker-compose.dev.yml build backend`.

---

## Task 3: Store foundations for runs — a third handler table and the run read model

Everything the runtime writes goes through `ProjectStore.apply`. Phase 1's
`apply` reads and rewrites `canvas.json` for every command, which is right for
a canvas mutation and wrong for appending a line to `run.log` forty times a
stage. This task adds the third handler table, the on-disk run-state contract,
the read models the API and the runtime need, and three correctness fixes in
Phase 1 code that run linking would otherwise trip on.

**Read before starting:** SPEC §3 (the file contract), §5 (run lifecycle),
§12; the spec-delta table above, rows A, D and N.

**Files:**
- Create: `backend/wocai/store/runstate.py`
- Modify: `backend/wocai/store/commands.py`, `backend/wocai/store/store.py`,
  `backend/wocai/store/canvas.py`, `backend/wocai/main.py`
- Test: `backend/tests/test_run_store.py`; extend
  `backend/tests/test_object_commands.py`

**Interfaces:**
- Consumes: `models.types.Usage` (Task 2) — reused rather than redefined, so a
  stage's recorded spend and the adapter's reported spend cannot drift apart.
- Produces:
  - `runstate.StageStatus`, `runstate.RunStatus`, `runstate.StageState`,
    `runstate.RunState`, `runstate.run_dir(agent, run_id) -> str`,
    `runstate.RUNTIME_OWNED`
  - `commands.FILE_HANDLERS`, `commands.AppendFile`, `commands.WriteRunState`,
    `commands.CreateRunFolder`, `commands.UpdateAgentSettings`
  - `CommandResult.canvas_changed: bool`
  - `ProjectStore.read_run(project, agent, run_id) -> RunState`,
    `.list_runs(project, agent=None) -> list[RunState]`,
    `.agent_settings(project, agent) -> AgentSettings`,
    `.agents_using_model(label) -> list[str]`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_run_store.py`:

```python
from pathlib import Path

import pytest

from wocai.models.types import Usage
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    AppendFile,
    Author,
    Connect,
    CreateAgent,
    CreateOutput,
    CreateProject,
    CreateRunFolder,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStore

USER = Author()
RUNNER = Author(kind="agent_run", id="20260902-101500")
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    return made


def state(run_id: str = "20260902-101500", **overrides) -> RunState:
    fields = dict(
        run_id=run_id,
        project="demo",
        agent="extractor",
        status="running",
        created_at="2026-09-02T10:15:00Z",
        model={"label": "glm", "name": "glm-test"},
        stages=[StageState(folder="10-extract")],
    )
    fields.update(overrides)
    return RunState(**fields)


async def test_appending_does_not_rewrite_canvas_json(store):
    """The reason FILE_HANDLERS exists. A stage appends to run.log on every
    iteration; if that went through the canvas path, canvas.json would be
    rewritten dozens of times per stage and a full project view broadcast
    with each one."""
    root = store.project_root("demo")
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    before = (root / "canvas.json").read_bytes()
    before_mtime = (root / "canvas.json").stat().st_mtime_ns
    for line in ("one\n", "two\n"):
        await store.apply(
            AppendFile(project="demo", path="agents/extractor/runs/r1/run.log", text=line),
            RUNNER,
        )
    assert (root / "canvas.json").read_bytes() == before
    assert (root / "canvas.json").stat().st_mtime_ns == before_mtime
    assert (root / "agents/extractor/runs/r1/run.log").read_text() == "one\ntwo\n"


async def test_appending_to_a_new_file_reports_a_canvas_change(store):
    """Creating a path can flip a node from placeholder to ok, so the first
    append must broadcast; later appends to the same file must not."""
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    first = await store.apply(
        AppendFile(project="demo", path="agents/extractor/runs/r1/run.log", text="a\n"), RUNNER
    )
    second = await store.apply(
        AppendFile(project="demo", path="agents/extractor/runs/r1/run.log", text="b\n"), RUNNER
    )
    assert first.canvas_changed is True
    assert second.canvas_changed is False


async def test_appending_outside_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(AppendFile(project="demo", path="../escape.log", text="x"), RUNNER)


async def test_appending_to_canvas_json_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(AppendFile(project="demo", path="canvas.json", text="x"), RUNNER)
    assert exc.value.code == "store_owned"


async def test_run_state_round_trips_through_the_store(store):
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="20260902-101500"), RUNNER)
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="20260902-101500", state=state()),
        RUNNER,
    )
    read = store.read_run("demo", "extractor", "20260902-101500")
    assert read.status == "running"
    assert read.stages[0].folder == "10-extract"
    assert read.model["label"] == "glm"


async def test_a_running_run_with_no_live_task_reads_as_interrupted(store):
    """SPEC delta H. The backend restarted mid-run; the file still says
    "running". Reported as interrupted, never rewritten on read — a read
    that repairs state is a canvas that lies."""
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=state("r1")), RUNNER
    )
    assert store.read_run("demo", "extractor", "r1", live={"r1"}).status == "running"
    assert store.read_run("demo", "extractor", "r1", live=set()).status == "interrupted"
    on_disk = (store.project_root("demo") / "agents/extractor/runs/r1/run.json").read_text()
    assert '"running"' in on_disk  # untouched


async def test_listing_runs_is_newest_first_and_skips_folders_with_no_state(store):
    for run_id in ("20260902-101500", "20260902-101600"):
        await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), RUNNER)
        await store.apply(
            WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state(run_id)),
            RUNNER,
        )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="20260902-101700"), RUNNER)
    listed = [run.run_id for run in store.list_runs("demo", "extractor")]
    assert listed == ["20260902-101600", "20260902-101500"]


async def test_run_state_is_written_atomically(store, monkeypatch):
    """A half-written run.json is read by the run monitor a second later."""
    import os

    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    seen: list[tuple[str, str]] = []
    real_replace = os.replace

    def spy(src, dst, *args, **kwargs):
        seen.append((str(src), str(dst)))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", spy)
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=state("r1")), RUNNER
    )
    assert any(dst.endswith("run.json") for _, dst in seen)


async def test_agent_settings_round_trip(store):
    await store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            model="glm",
            budgets={"stage_token_budget": 5000, "max_iterations": None},
        ),
        USER,
    )
    settings = store.agent_settings("demo", "extractor")
    assert settings.model == "glm"
    assert settings.budgets.stage_token_budget == 5000
    assert settings.budgets.max_iterations is None


async def test_agents_using_a_model_are_found_across_projects(store):
    await store.apply(CreateProject(name="other"), USER)
    await store.apply(CreateAgent(project="other", name="summarizer", position=ORIGIN), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="glm", budgets={}), USER
    )
    await store.apply(
        UpdateAgentSettings(project="other", agent="summarizer", model="glm", budgets={}), USER
    )
    assert sorted(store.agents_using_model("glm")) == ["demo/extractor", "other/summarizer"]
    assert store.agents_using_model("absent") == []


async def test_two_output_placeholders_cannot_share_a_filename(store):
    """Materialization matches a placeholder by filename (delta N). Two
    placeholders called report.md under one agent would make that ambiguous,
    so the ambiguity is refused at creation instead of guessed at later."""
    await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    with pytest.raises(PathError) as exc:
        await store.apply(
            CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN),
            USER,
        )
    assert exc.value.code == "name_conflict"


async def test_a_data_out_edge_must_point_at_the_source_agents_own_output(store):
    """Delta D: ownership is encoded twice (the edge and the runs/ path prefix);
    they must agree, or materialization has to guess which one meant it."""
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    canvas = read_canvas(store.project_root("demo"))
    other = next(n for n in canvas.nodes if n.path == "agents/other")
    output = next(n for n in canvas.nodes if n.type == "output")
    with pytest.raises(PathError) as exc:
        await store.apply(
            Connect(project="demo", source=other.id, target=output.id, type="data_out"), USER
        )
    assert exc.value.code == "invalid_edge"


async def test_an_output_pointing_into_a_finished_run_reads_missing_not_placeholder(store):
    """Phase 1 left this refinement to Phase 2 explicitly. A pre-run Output is
    a placeholder; one repointed into a completed run whose file was then
    deleted is genuinely missing."""
    root = store.project_root("demo")
    result = await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    node_id = result.node_id
    node = next(n for n in store.get_project("demo").canvas.nodes if n.id == node_id)
    assert node.status == "placeholder"

    (root / "agents/extractor/runs/r1").mkdir(parents=True)
    from wocai.store.commands import RepointNode

    await store.apply(
        RepointNode(project="demo", node=node_id, path="agents/extractor/runs/r1/report.md"), USER
    )
    node = next(n for n in store.get_project("demo").canvas.nodes if n.id == node_id)
    assert node.status == "missing"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_run_store.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.runstate'`

- [ ] **Step 3: Write `store/runstate.py`**

```python
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from wocai.models.types import Usage

StageStatus = Literal["pending", "running", "finished", "failed", "skipped", "cancelled"]
RunStatus = Literal["pending", "running", "finished", "failed", "cancelled", "interrupted"]

RUN_STATE_FILE = "run.json"
RUN_REPORT_FILE = "run-report.md"
RUN_LOG_FILE = "run.log"

RUNTIME_OWNED = frozenset({RUN_STATE_FILE, RUN_REPORT_FILE, RUN_LOG_FILE})
"""Files inside a run folder that the runtime writes and the agent may not.

SPEC §5 gives the agent the whole run folder; this is the one carve-out
(delta C). The agent's account of a stage reaches the report through
`finish_stage` — letting it rewrite `run-report.md` directly would let a run
edit its own trail, and the trail is the point.
"""


class StageState(BaseModel):
    folder: str
    status: StageStatus = "pending"
    attempts: int = 0
    """Incremented per resume. Usage and iterations below are CUMULATIVE across
    attempts; `reason` describes the most recent one. A resume that overwrote
    them would erase the spend of the attempt that failed."""
    started_at: str | None = None
    finished_at: str | None = None
    iterations: int = 0
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    outputs: list[str] = Field(default_factory=list)
    reason: str | None = None


class RunState(BaseModel):
    run_id: str
    project: str
    agent: str
    status: RunStatus = "pending"
    created_at: str
    finished_at: str | None = None
    resumed_at: str | None = None
    model: dict[str, str] = Field(default_factory=dict)
    """`{"label": …, "name": …}` — the label alone stops being a record of what
    ran the moment someone edits the registry. No base URL, no key, ever."""
    inputs: list[str] = Field(default_factory=list)
    upstream: list[str] = Field(default_factory=list)
    stages: list[StageState] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    reason: str | None = None

    @property
    def agent_path(self) -> str:
        return f"agents/{self.agent}"


def runs_dir(agent: str) -> str:
    return f"agents/{agent}/runs"


def run_dir(agent: str, run_id: str) -> str:
    return f"{runs_dir(agent)}/{run_id}"
```

- [ ] **Step 4: Add `canvas_changed` and the file-handler table to `commands.py`**

New imports this step needs at the top of `commands.py`:

```python
from wocai.store.runstate import RUN_STATE_FILE, RunState, run_dir, runs_dir
```

(`os` and `Field` are already imported.) Then change `CommandResult` and add
the table beside the two existing ones:

```python
class CommandResult(BaseModel):
    changed_paths: list[str] = Field(default_factory=list)
    node_id: str | None = None
    project_id: str | None = None
    canvas_changed: bool = True
    """Whether this command can have changed what the canvas shows.

    True for every canvas command by definition. For a file command it is
    True only when a path was CREATED or REMOVED: a node's derived status
    (`_status_for`) turns on a file's existence, not its content, so
    overwriting or appending to a file that already existed cannot change
    what any node reports. Appending a run.log line forty times a stage must
    not broadcast forty full project views.
    """


# Handlers that write files inside one project and never touch the canvas.
# They still take the project lock — a run appending to run.log must not
# interleave with a canvas transaction on that project — but they skip the
# read_canvas/write_canvas round trip that every canvas command pays for.
FileHandler = Callable[[Path, Command], CommandResult]
FILE_HANDLERS: dict[type[Command], FileHandler] = {}
```

Move `WriteFile` and `DeleteFile` to the new table (they never mutated the
canvas either) and add the four new commands:

```python
class AppendFile(Command):
    project: str
    path: str
    text: str


class CreateRunFolder(Command):
    project: str
    agent: str
    run_id: str


class WriteRunState(Command):
    project: str
    agent: str
    run_id: str
    state: RunState


class Budgets(BaseModel):
    stage_token_budget: int | None = None
    max_iterations: int | None = None


class AgentSettings(BaseModel):
    """`agent.json` (SPEC §2). Null means "use the app default" — an explicit
    absence, not a zero, so raising an app default lifts every agent that
    never overrode it."""

    model: str | None = None
    budgets: Budgets = Field(default_factory=Budgets)


class UpdateAgentSettings(Command):
    project: str
    agent: str
    model: str | None = None
    budgets: Budgets = Field(default_factory=Budgets)


def _write_file(root: Path, cmd: WriteFile) -> CommandResult:
    assert_writable(root, cmd.path)
    target = resolve_in_project(root, cmd.path)
    if target.is_dir():
        raise PathError("name_conflict", f"{cmd.path!r} is a folder, not a file")
    created = not target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(cmd.text, encoding="utf-8", newline="\n")
    return CommandResult(changed_paths=[cmd.path], canvas_changed=created)


def _delete_file(root: Path, cmd: DeleteFile) -> CommandResult:
    assert_writable(root, cmd.path)
    target = resolve_in_project(root, cmd.path)
    if not target.is_file():
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    target.unlink()
    return CommandResult(changed_paths=[cmd.path], canvas_changed=True)


def _append_file(root: Path, cmd: AppendFile) -> CommandResult:
    assert_writable(root, cmd.path)
    target = resolve_in_project(root, cmd.path)
    if target.is_dir():
        raise PathError("name_conflict", f"{cmd.path!r} is a folder, not a file")
    created = not target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    # newline="" so the caller's own "\n" is written literally: a run.log
    # written in the container and read on a Windows host must be one file,
    # not one whose line endings depend on where the backend ran.
    with open(target, "a", encoding="utf-8", newline="") as handle:
        handle.write(cmd.text)
    return CommandResult(changed_paths=[cmd.path], canvas_changed=created)


def _create_run_folder(root: Path, cmd: CreateRunFolder) -> CommandResult:
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    if not (root / "agents" / cmd.agent).is_dir():
        raise PathError("not_found", f"No agent named {cmd.agent!r}")
    relpath = run_dir(cmd.agent, cmd.run_id)
    target = resolve_in_project(root, relpath)
    if target.exists():
        raise PathError("name_conflict", f"Run {cmd.run_id!r} already exists")
    target.mkdir(parents=True)
    return CommandResult(changed_paths=[relpath], canvas_changed=True)


def _write_run_state(root: Path, cmd: WriteRunState) -> CommandResult:
    """The store owns run.json's location and serialization, not the runtime.

    The runtime hands over a RunState and never learns that it lands at
    `runs/<id>/run.json` — that is the layout knowledge the store seam exists
    to keep in one place (SPEC §9, the future database swap).
    """
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    relpath = f"{run_dir(cmd.agent, cmd.run_id)}/{RUN_STATE_FILE}"
    target = resolve_in_project(root, relpath)
    if not target.parent.is_dir():
        raise PathError("not_found", f"Run folder for {cmd.run_id!r} does not exist")
    created = not target.exists()
    # Atomic, same reason as canvas.json: the run monitor polls this file
    # while the run is writing it, and must never read half of one.
    tmp = target.parent / f".{RUN_STATE_FILE}.tmp"
    tmp.write_text(cmd.state.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return CommandResult(changed_paths=[relpath], canvas_changed=created)


def _update_agent_settings(root: Path, cmd: UpdateAgentSettings) -> CommandResult:
    validate_segment(cmd.agent)
    target = root / "agents" / cmd.agent / "agent.json"
    if not target.parent.is_dir():
        raise PathError("not_found", f"No agent named {cmd.agent!r}")
    settings = AgentSettings(model=cmd.model, budgets=cmd.budgets)
    target.write_text(settings.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    return CommandResult(
        changed_paths=[f"agents/{cmd.agent}/agent.json"], canvas_changed=False
    )


FILE_HANDLERS[WriteFile] = _write_file
FILE_HANDLERS[DeleteFile] = _delete_file
FILE_HANDLERS[AppendFile] = _append_file
FILE_HANDLERS[CreateRunFolder] = _create_run_folder
FILE_HANDLERS[WriteRunState] = _write_run_state
FILE_HANDLERS[UpdateAgentSettings] = _update_agent_settings
```

Delete the `CANVAS_HANDLERS[WriteFile]` and `CANVAS_HANDLERS[DeleteFile]`
registrations and the old `(root, canvas, cmd)` signatures of those two
handlers — no compatibility shim, no second registration
(`.claude/rules/rules.md`: no legacy, no dead code). Their tests in
`test_file_and_graph_commands.py` drive them through `store.apply` and keep
passing unchanged.

- [ ] **Step 5: Add the `CreateOutput` uniqueness check**

In `_create_output`, before appending the node:

```python
    relpath = f"agents/{cmd.agent}/runs/{cmd.filename}"
    # A placeholder is matched to a produced file by filename (delta N), so two
    # placeholders named report.md under one agent would make materialization
    # ambiguous. Refuse the ambiguity at creation rather than guess later.
    if any(node.path == relpath for node in canvas.nodes):
        raise PathError(
            "name_conflict",
            f"Agent {cmd.agent!r} already has an Output placeholder named {cmd.filename!r}",
        )
```

- [ ] **Step 6: Add the `data_out` ownership check in `canvas.py`**

At the end of `validate_edge`, after the pairing check:

```python
    if edge_type == "data_out" and not target.path.startswith(f"{source.path}/runs/"):
        # Delta D: ownership is stated twice — by the edge and by the Output's
        # path under `agents/<a>/runs/` — so they must agree. Without this an
        # Output created for one agent can be wired as another's, and
        # materialization has no non-arbitrary way to decide which meant it.
        raise PathError(
            "invalid_edge",
            f"That Output belongs to {target.path.split('/')[1]!r}, not to "
            f"{source.path.split('/')[1]!r} — an agent can only produce its own outputs",
        )
```

- [ ] **Step 7: Teach `apply` the third table, and refine `_status_for`**

In `store.py`'s `apply`, add the file branch. Order matters: check the file
table before the canvas table, and keep the "no handler" error last.

```python
        async with self._hold(cmd.locked_projects()):
            if project_handler is not None:
                result = project_handler(self.projects_root, cmd)
                project_id = result.project_id or getattr(cmd, "project", None)
            elif file_handler is not None:
                project_id = cmd.project  # type: ignore[attr-defined]
                result = file_handler(self.project_root(project_id), cmd)
            else:
                project_id = cmd.project  # type: ignore[attr-defined]
                root = self.project_root(project_id)
                canvas = read_canvas(root)
                result = canvas_handler(root, canvas, cmd)
                write_canvas(root, canvas)
            # Phase 4 appends the history entry HERE — unchanged from Phase 1,
            # and now covering all three tables at the same single point.
```

Refine `_status_for`'s Output branch:

```python
    if target.exists():
        return "ok"
    if node.type == "output" and not _points_into_a_run(node.path):
        # SPEC §2: an Output wired before any run is a legitimate placeholder.
        # Once a run has materialized it, its path names a specific run folder
        # — and a file that has vanished from a completed run is genuinely
        # missing, not "not produced yet". Phase 1 marked this as the exact
        # refinement Phase 2 owes.
        return "placeholder"
    return "missing"


def _points_into_a_run(path: str) -> bool:
    """True for `agents/<a>/runs/<run-id>/<file…>`, false for the placeholder
    shape `agents/<a>/runs/<file>`. `CreateOutput` validates the filename as a
    single segment, so the two shapes are distinguishable by depth alone."""
    parts = PurePosixPath(path).parts
    return len(parts) > 4 and parts[0] == "agents" and parts[2] == "runs"
```

- [ ] **Step 8: Widen the unplaced-files tray to cover the latest run**

Delta B's ruling is only safe because nothing a run produced is hidden. Phase
1's `_unplaced` scans `files/` alone, so once materialization links only
declared outputs, an agent's scratch files would exist on disk with nothing in
the UI pointing at them. Extend the scan:

```python
    def _unplaced(self, root: Path, referenced: set[str]) -> list[str]:
        """Files on disk that no node points at (SPEC §12, the unplaced tray).

        Two sources. `files/` is Phase 1's: something the user copied in by
        hand. The latest run of each agent is Phase 2's: since only DECLARED
        outputs become Output nodes (delta B), the rest of what a run produced
        would otherwise be invisible in the app while sitting on disk — which
        is the "canvas never lies" rule failing in the quiet direction.

        Only the LATEST run per agent, deliberately. Every run of every agent
        would grow without bound and bury today's work under last week's, and
        the older runs are reachable from the run list anyway.
        """
        found: list[str] = []
        files_dir = root / "files"
        if files_dir.is_dir():
            found += [
                entry.relative_to(root).as_posix()
                for entry in files_dir.rglob("*")
                if entry.is_file()
            ]
        for slug in self._agent_slugs(root):
            latest = next(iter(self.list_runs(root.name, slug)), None)
            if latest is None:
                continue
            run_root = root / run_dir(slug, latest.run_id)
            found += [
                entry.relative_to(root).as_posix()
                for entry in run_root.iterdir()
                if entry.is_file() and entry.name not in RUNTIME_OWNED
            ]
        return sorted(path for path in found if path not in referenced)
```

Add this test to `test_run_store.py`:

```python
async def test_a_runs_undeclared_files_surface_in_the_unplaced_tray(store):
    """The other half of delta B's ruling. Only declared outputs become nodes,
    so everything else a run produced has to be visible somewhere or the app is
    quietly hiding work that happened."""
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    for name in ("report.md", "scratch.py", "run.log"):
        await store.apply(
            WriteFile(project="demo", path=f"agents/extractor/runs/r1/{name}", text="x"), RUNNER
        )
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=state("r1")), RUNNER
    )
    unplaced = store.get_project("demo").unplaced
    assert "agents/extractor/runs/r1/scratch.py" in unplaced
    assert "agents/extractor/runs/r1/report.md" in unplaced
    # run.log is the runtime's own bookkeeping, not something the agent left.
    assert "agents/extractor/runs/r1/run.log" not in unplaced
```

`root.name` is the project id, which `list_runs` needs; if that reads
awkwardly, thread the project id through `_unplaced` from `get_project`
instead of deriving it from the path. Do not reach for the filesystem twice to
avoid the argument.

- [ ] **Step 9: Add the read models to `ProjectStore`**

```python
    def read_run(
        self, project_id: str, agent: str, run_id: str, live: set[str] | None = None
    ) -> RunState:
        """One run's state, with `running` corrected to `interrupted` when no
        task is actually running it (delta H).

        Derived on read and NEVER written back. A read that repairs state is
        a canvas that lies about when it was repaired; the run folder is the
        record, and this is only how it is reported.
        """
        root = self.project_root(project_id)
        validate_segment(agent)
        validate_segment(run_id)
        path = resolve_in_project(root, f"{run_dir(agent, run_id)}/{RUN_STATE_FILE}")
        if not path.is_file():
            raise PathError("not_found", f"No run {run_id!r} for agent {agent!r}")
        try:
            state = RunState.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise PathError("not_found", f"{run_id}/{RUN_STATE_FILE} is not valid run state") from exc
        if state.status in ("running", "pending") and run_id not in (live or set()):
            return state.model_copy(
                update={
                    "status": "interrupted",
                    "reason": state.reason or "The backend stopped while this run was in progress",
                }
            )
        return state

    def list_runs(
        self, project_id: str, agent: str | None = None, live: set[str] | None = None
    ) -> list[RunState]:
        """Newest first. A run folder with no run.json is skipped, not invented:
        it means a run was created and the backend died before its first write."""
        root = self.project_root(project_id)
        agents = [agent] if agent else self._agent_slugs(root)
        found: list[RunState] = []
        for slug in agents:
            runs_root = root / runs_dir(slug)
            if not runs_root.is_dir():
                continue
            for entry in runs_root.iterdir():
                if not entry.is_dir() or not (entry / RUN_STATE_FILE).is_file():
                    continue
                found.append(self.read_run(project_id, slug, entry.name, live=live))
        return sorted(found, key=lambda run: (run.created_at, run.run_id), reverse=True)

    def agent_settings(self, project_id: str, agent: str) -> AgentSettings:
        root = self.project_root(project_id)
        validate_segment(agent)
        path = resolve_in_project(root, f"agents/{agent}/agent.json")
        if not path.is_file():
            raise PathError("not_found", f"No agent named {agent!r}")
        try:
            return AgentSettings.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise PathError("not_found", f"agents/{agent}/agent.json is not valid settings") from exc

    def agents_using_model(self, label: str) -> list[str]:
        """`<project>/<agent>` for every agent referencing this model label.

        Read-only, across every project: SPEC §8 says deleting a model in use
        prompts for a replacement, and it cannot prompt without knowing who.
        A project whose agent.json is unreadable is skipped rather than
        crashing the delete — one broken project must not make the registry
        unusable.
        """
        using: list[str] = []
        for summary in self.list_projects():
            root = self.projects_root / summary.id
            for slug in self._agent_slugs(root):
                try:
                    if self.agent_settings(summary.id, slug).model == label:
                        using.append(f"{summary.id}/{slug}")
                except PathError:
                    continue
        return sorted(using)

    def _agent_slugs(self, root: Path) -> list[str]:
        agents = root / "agents"
        if not agents.is_dir():
            return []
        return sorted(entry.name for entry in agents.iterdir() if entry.is_dir())
```

- [ ] **Step 10: Honour `canvas_changed` in `main.py`**

```python
    async def on_change(project_id: str, info: dict) -> None:
        try:
            view = store.get_project(project_id) if info["canvas_changed"] else None
        except PathError:
            await hub.broadcast(project_id, "project.deleted", {}, info["author"])
            return
        if view is not None:
            await hub.broadcast(project_id, "canvas.changed", view.model_dump(), info["author"])
        for path in info["changed_paths"]:
            await hub.broadcast(project_id, "file.changed", {"path": path}, info["author"])
```

and pass the flag through `_notify`:

```python
            {
                "command": type(cmd).__name__,
                "author": author.model_dump(),
                "changed_paths": result.changed_paths,
                "canvas_changed": result.canvas_changed,
            },
```

A deleted project is still reported: `get_project` raising `PathError` is how
`DeleteProject` is detected today, so that branch must run before the flag is
consulted — which is why the `try` wraps the conditional rather than sitting
inside it.

- [ ] **Step 11: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_run_store.py -v`
Expected: PASS.

- [ ] **Step 12: Checkpoint — and expect two Phase 1 tests to need updating**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

`test_object_commands.py::test_every_registered_command_declares_the_projects_it_locks`
iterates `PROJECT_HANDLERS` and `CANVAS_HANDLERS`; add `FILE_HANDLERS` to that
list so the new commands are covered by the same lock-keyspace guard. If any
other Phase 1 test fails, read it before changing it: `WriteFile` and
`DeleteFile` moving tables is the only intended behavior change, and their
observable behavior through `apply` is identical.

---

## Task 4: Model manager, config API, and the connection test

Delivers the rest of TASK-014 and TASK-016's test round-trip. After this task
a model can be configured through the API and proved to work — against the
mock provider in tests, and against z.ai by hand.

**Read before starting:** SPEC §8 in full, and delta L in the table above.

**Files:**
- Create: `backend/wocai/models/manager.py`, `backend/wocai/api/config.py`
- Modify: `backend/wocai/api/deps.py`, `backend/wocai/api/__init__.py`,
  `backend/wocai/main.py`, `backend/tests/test_api.py` (route count + module list)
- Test: `backend/tests/test_config_api.py`

**Interfaces:**
- Consumes: `store.config.ConfigStore`, `models.openai_compat.OpenAICompatAdapter`,
  `models.types.{Message, ModelAdapter, ModelError}`,
  `ProjectStore.agents_using_model`, `commands.UpdateAgentSettings` (Task 3)
- Produces:
  - `manager.TestConnectionResult(ok, latency_ms, model, sample)`
  - `manager.ModelManager(config, client)` with `adapter_for(label) -> ModelAdapter`,
    `async test_connection(label) -> TestConnectionResult`, `async aclose()`
  - `api.deps.get_config`, `api.deps.get_models`
  - routes: `GET/POST /api/config/models`, `PATCH/DELETE /api/config/models/{label}`,
    `POST /api/config/models/{label}/test`, `GET/PUT /api/config/app`,
    `GET/PATCH /api/projects/{id}/agents/{agent}/settings`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_config_api.py`:

```python
from pathlib import Path

import httpx
import pytest

from tests.mock_openai import MockOpenAI, ok_text
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore

SECRET = "sk-never-echo-this-0001"


@pytest.fixture
def app_and_mock(tmp_path: Path, monkeypatch):
    """A real app whose model calls land in an in-process mock provider.

    `create_app` takes an optional ModelManager so tests can supply one built
    on the mock's transport. Without that seam the only way to test the API's
    model behavior would be to reach into module globals, and Task 8's
    fake-LLM integration test needs the same door.
    """
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    mock = MockOpenAI()
    manager = ModelManager(
        config=ConfigStore(config_root=tmp_path / "config"), client=mock.client()
    )
    app = create_app(model_manager=manager)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, mock, tmp_path


def model_body(**overrides) -> dict:
    body = {
        "label": "glm",
        "base_url": "http://mock",
        "model": "glm-test",
        "api_key": SECRET,
        "temperature": 0.2,
        "max_tokens": 256,
    }
    body.update(overrides)
    return body


async def test_a_created_model_is_listed_without_its_key(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body())
        assert created.status_code == 200, created.text
        assert SECRET not in created.text
        listed = await http.get("/api/config/models")
    assert SECRET not in listed.text
    entry = listed.json()["models"][0]
    assert entry["label"] == "glm"
    assert entry["key_set"] is True
    assert "api_key" not in entry


async def test_no_config_response_ever_contains_the_key(app_and_mock):
    """The one assertion this whole feature exists to keep true (SPEC §8)."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        responses = [
            await http.get("/api/config/models"),
            await http.patch("/api/config/models/glm", json={"temperature": 0.9}),
            await http.get("/api/config/app"),
        ]
    for response in responses:
        assert SECRET not in response.text
        for size in (4, 8, 12):
            assert SECRET[-size:] not in response.text


async def test_patching_without_a_key_keeps_the_stored_one(app_and_mock):
    """A client that round-trips the masked view must not blank the key."""
    http, mock, tmp_path = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        patched = await http.patch("/api/config/models/glm", json={"temperature": 0.7})
        assert patched.status_code == 200
        assert patched.json()["temperature"] == 0.7
        mock.push(ok_text("ok"))
        await http.post("/api/config/models/glm/test")
    assert mock.requests[0]["authorization"] == f"Bearer {SECRET}"


async def test_patching_with_a_key_replaces_it(app_and_mock):
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.patch("/api/config/models/glm", json={"api_key": "sk-rotated-0002"})
        mock.push(ok_text("ok"))
        await http.post("/api/config/models/glm/test")
    assert mock.requests[0]["authorization"] == "Bearer sk-rotated-0002"


async def test_a_model_may_name_a_key_file_instead_of_an_inline_key(app_and_mock):
    """Delta L. The key on this machine already lives at config/zai.key;
    making the user paste it through a browser would be worse hygiene."""
    http, mock, tmp_path = app_and_mock
    (tmp_path / "config" / "provider.key").write_text(SECRET + "\n", encoding="utf-8")
    async with http:
        created = await http.post(
            "/api/config/models", json=model_body(api_key=None, api_key_file="provider.key")
        )
        assert created.status_code == 200, created.text
        assert created.json()["key_file"] == "provider.key"
        mock.push(ok_text("ok"))
        await http.post("/api/config/models/glm/test")
    assert mock.requests[0]["authorization"] == f"Bearer {SECRET}"


async def test_the_connection_test_reports_latency_and_the_reply(app_and_mock):
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        mock.push(ok_text("ok"))
        response = await http.post("/api/config/models/glm/test")
    body = response.json()
    assert body["ok"] is True
    assert body["model"] == "glm-test"
    assert body["sample"] == "ok"
    assert body["latency_ms"] >= 0


async def test_a_failing_connection_test_returns_the_envelope_not_a_500(app_and_mock):
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        mock.push((401, {"error": "nope"}))
        response = await http.post("/api/config/models/glm/test")
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "model_unreachable"
    assert "model settings" in error["message"].lower()
    assert SECRET not in response.text


async def test_deleting_a_model_in_use_refuses_and_names_the_agents(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "glm", "budgets": {"stage_token_budget": None, "max_iterations": None}},
        )
        refused = await http.delete("/api/config/models/glm")
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "model_in_use"
    assert "demo/extractor" in error["detail"]


async def test_deleting_with_a_replacement_repoints_every_agent(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/config/models", json=model_body(label="backup"))
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "glm", "budgets": {"stage_token_budget": None, "max_iterations": None}},
        )
        deleted = await http.delete("/api/config/models/glm", params={"replacement": "backup"})
        assert deleted.status_code == 204
        settings = await http.get("/api/projects/demo/agents/extractor/settings")
    assert settings.json()["model"] == "backup"


async def test_the_assistant_model_counts_as_a_use(app_and_mock):
    """Phase 3 reads app.json's assistant_model; deleting it out from under
    that setting now would leave Phase 3 pointing at nothing."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        settings = (await http.get("/api/config/app")).json()
        settings["assistant_model"] = "glm"
        await http.put("/api/config/app", json=settings)
        refused = await http.delete("/api/config/models/glm")
    assert refused.status_code == 409
    assert "the Assistant" in refused.json()["error"]["detail"]


async def test_a_replacement_must_itself_exist(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        response = await http.delete("/api/config/models/glm", params={"replacement": "ghost"})
    assert response.status_code == 404


async def test_the_label_in_the_path_wins_and_a_conflicting_body_is_refused(app_and_mock):
    """Renaming a model would orphan every agent.json referencing the old
    label, so a PATCH may not change it — and silently ignoring a supplied
    label would be worse than refusing it."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        response = await http.patch("/api/config/models/glm", json={"label": "renamed"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_name"


async def test_app_settings_round_trip_through_the_api(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["max_iterations"] = 12
        saved = await http.put("/api/config/app", json=current)
    assert saved.json()["defaults"]["max_iterations"] == 12


async def test_agent_settings_default_to_nulls_before_anything_is_set(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert settings == {
        "model": None,
        "budgets": {"stage_token_budget": None, "max_iterations": None},
    }


async def test_pointing_an_agent_at_an_unknown_model_is_refused(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        response = await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "ghost", "budgets": {}},
        )
    assert response.status_code == 404
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_config_api.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.models.manager'`

- [ ] **Step 3: Write `models/manager.py`**

```python
from __future__ import annotations

import time

import httpx
from pydantic import BaseModel

from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import Message, ModelAdapter
from wocai.store.config import ConfigStore

# Long enough to prove the round trip, short enough that a wedged provider
# does not hold an HTTP request open for two minutes.
TEST_TIMEOUT_S = 30.0
SAMPLE_LIMIT = 200


class TestConnectionResult(BaseModel):
    ok: bool
    latency_ms: int
    model: str
    sample: str


class ModelManager:
    """Turns a configured label into an adapter, and proves one works.

    Owns exactly one `httpx.AsyncClient` for the process: connection pooling
    across a run's dozens of calls is the difference between a TLS handshake
    per iteration and none.
    """

    def __init__(self, config: ConfigStore, client: httpx.AsyncClient | None = None) -> None:
        self._config = config
        self._client = client or httpx.AsyncClient()

    def adapter_for(self, label: str) -> ModelAdapter:
        """Build a fresh adapter per call, resolving the key each time.

        Not cached, deliberately: a user who rotates a key or edits a base URL
        expects the next run to use it, and a cached adapter would keep the
        old one until a restart — a bug that looks like the provider's fault.
        """
        entry = self._config.entry(label)
        return OpenAICompatAdapter(
            label=entry.label,
            base_url=entry.base_url,
            model=entry.model,
            api_key=self._config.resolve_key(entry),
            temperature=entry.temperature,
            max_tokens=entry.max_tokens,
            client=self._client,
        )

    async def test_connection(self, label: str) -> TestConnectionResult:
        """A real round trip (SPEC §8). Costs a handful of tokens, on purpose:
        anything cheaper would prove the URL parses, not that the model answers."""
        entry = self._config.entry(label)
        adapter = self.adapter_for(label)
        started = time.perf_counter()
        response = await adapter.complete(
            [Message(role="user", content="Reply with the single word: ok")], []
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return TestConnectionResult(
            ok=True,
            latency_ms=elapsed_ms,
            model=entry.model,
            sample=(response.message.content or "")[:SAMPLE_LIMIT],
        )

    async def aclose(self) -> None:
        await self._client.aclose()
```

- [ ] **Step 4: Write `api/config.py`**

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import current_author, get_config, get_models, get_store
from wocai.models.manager import ModelManager, TestConnectionResult
from wocai.models.types import ModelError
from wocai.store.commands import Author, Budgets, UpdateAgentSettings
from wocai.store.config import AppSettings, ConfigStore, ModelEntry, ModelView
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

router = APIRouter()


class ModelRequest(BaseModel):
    """What a client may send. `api_key` is write-only: it exists here and in
    no response model anywhere in the app.

    On PATCH, an ABSENT `api_key` means "keep the stored one" — distinguished
    from an explicit null by `model_fields_set`, because a UI that renders the
    masked view and submits the form back must not blank the key it was never
    shown.
    """

    label: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    api_key_file: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None


class AgentSettingsBody(BaseModel):
    model: str | None = None
    budgets: Budgets = Budgets()


@router.get("/config/models")
async def list_models(config: ConfigStore = Depends(get_config)) -> dict:
    return {"models": [m.model_dump() for m in config.list_models()]}


@router.post("/config/models", response_model=ModelView)
async def create_model(
    body: ModelRequest,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> ModelView:
    for field in ("label", "base_url", "model"):
        if getattr(body, field) is None:
            raise PathError("invalid_name", f"A model needs a {field.replace('_', ' ')}")
    entry = ModelEntry(
        label=body.label,
        base_url=body.base_url,
        model=body.model,
        api_key=body.api_key,
        api_key_file=body.api_key_file,
        **{
            key: value
            for key, value in (("temperature", body.temperature), ("max_tokens", body.max_tokens))
            if value is not None
        },
    )
    config.save_model(entry)
    return config.view(entry.label)


@router.patch("/config/models/{label}", response_model=ModelView)
async def update_model(
    label: str,
    body: ModelRequest,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> ModelView:
    if body.label is not None and body.label != label:
        # Every agent.json references a model BY LABEL. Renaming here would
        # silently orphan them all, so the rename is refused rather than
        # half-supported; delete and recreate is the honest path.
        raise PathError("invalid_name", "A model's label cannot be changed")
    existing = config.entry(label)
    sent = body.model_fields_set
    updated = existing.model_copy(
        update={
            field: getattr(body, field)
            for field in ("base_url", "model", "temperature", "max_tokens")
            if field in sent and getattr(body, field) is not None
        }
    )
    if "api_key" in sent or "api_key_file" in sent:
        # A key source was named, so it replaces the old one wholesale —
        # setting both fields from the merge would trip the XOR check.
        updated = updated.model_copy(
            update={"api_key": body.api_key, "api_key_file": body.api_key_file}
        )
    config.save_model(updated)
    return config.view(label)


@router.delete("/config/models/{label}", status_code=204)
async def delete_model(
    label: str,
    replacement: str | None = None,
    config: ConfigStore = Depends(get_config),
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> Response:
    config.entry(label)  # 404 before anything else if it does not exist
    settings = config.app_settings()
    users = store.agents_using_model(label)
    assistant_uses_it = settings.assistant_model == label

    if (users or assistant_uses_it) and replacement is None:
        detail = ", ".join([*users, *(["the Assistant's model"] if assistant_uses_it else [])])
        raise PathError(
            "model_in_use",
            f"{label!r} is still in use — choose a replacement model",
        ).with_detail(detail)

    if replacement is not None:
        if replacement == label:
            raise PathError("invalid_name", "The replacement must be a different model")
        config.entry(replacement)  # 404 if the replacement is not real
        for user in users:
            project_id, agent = user.split("/", 1)
            current = store.agent_settings(project_id, agent)
            await store.apply(
                UpdateAgentSettings(
                    project=project_id, agent=agent, model=replacement, budgets=current.budgets
                ),
                author,
            )
        if assistant_uses_it:
            config.save_app_settings(settings.model_copy(update={"assistant_model": replacement}))

    config.delete_model(label)
    return Response(status_code=204)


@router.post("/config/models/{label}/test")
async def test_model(
    label: str,
    models: ModelManager = Depends(get_models),
    author: Author = Depends(current_author),
) -> TestConnectionResult:
    try:
        return await models.test_connection(label)
    except ModelError as exc:
        # A provider failure is not the client's mistake and not our bug: 502.
        # The message is the adapter's, which already points at model settings
        # for an auth failure (SPEC §12) and never contains the key.
        raise PathError("model_unreachable", exc.message).with_detail(exc.kind) from exc


@router.get("/config/app")
async def read_app_settings(config: ConfigStore = Depends(get_config)) -> AppSettings:
    return config.app_settings()


@router.put("/config/app")
async def write_app_settings(
    body: AppSettings,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> AppSettings:
    if body.assistant_model is not None:
        config.entry(body.assistant_model)  # 404 rather than a dangling reference
    config.save_app_settings(body)
    return config.app_settings()


@router.get("/projects/{project_id}/agents/{agent}/settings")
async def read_agent_settings(
    project_id: str, agent: str, store: ProjectStore = Depends(get_store)
) -> AgentSettingsBody:
    settings = store.agent_settings(project_id, agent)
    return AgentSettingsBody(model=settings.model, budgets=settings.budgets)


@router.patch("/projects/{project_id}/agents/{agent}/settings")
async def write_agent_settings(
    project_id: str,
    agent: str,
    body: AgentSettingsBody,
    store: ProjectStore = Depends(get_store),
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
):
    if body.model is not None:
        # Fail closed at the boundary: an agent pointing at a model that does
        # not exist would only surface at Run, as a confusing mid-flight error.
        config.entry(body.model)
    from wocai.api.objects import run

    cmd = UpdateAgentSettings(
        project=project_id, agent=agent, model=body.model, budgets=body.budgets
    )
    return await run(store, cmd, author, project_id)
```

- [ ] **Step 5: Give `PathError` a detail, and register the new codes**

`PathError` currently carries only `code` and `message`, but the envelope has
always had a `detail` slot and `model_in_use` needs it to name the agents.
In `store/paths.py`:

```python
class PathError(Exception):
    """Raised when a path or name fails validation. `code` maps to the API envelope."""

    def __init__(self, code: str, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def with_detail(self, detail: str) -> "PathError":
        """Chainable, so a raise site reads as one expression."""
        self.detail = detail
        return self
```

In `main.py`, pass it through and register the new codes:

```python
_STATUS_FOR_CODE = {
    "path_outside_project": 400,
    "invalid_name": 400,
    "store_owned": 400,
    "not_found": 404,
    "name_conflict": 409,
    "invalid_edge": 409,
    "out_of_scope": 403,
    "model_not_configured": 409,
    "model_in_use": 409,
    "run_in_progress": 409,
    "upstream_not_produced": 409,
    "model_unreachable": 502,
}
```

```python
    @app.exception_handler(PathError)
    async def handle_path_error(request: Request, exc: PathError) -> JSONResponse:
        return _envelope(exc.code, exc.message, exc.detail)
```

A code missing from that table silently becomes a 400, so add each one in the
task that first raises it.

- [ ] **Step 6: Wire the new components into `create_app`**

```python
def create_app(model_manager: ModelManager | None = None) -> FastAPI:
    settings = load_settings()
    hub = EventHub()
    store = ProjectStore(projects_root=settings.projects_root)
    config = ConfigStore(config_root=settings.config_root)
    models = model_manager or ModelManager(config=config)
    ...
    app.state.config = config
    app.state.models = models

    @app.on_event("shutdown")
    async def close_models() -> None:
        await models.aclose()
```

The `model_manager` parameter is the test seam: it is how Task 4's mock
provider and Task 8's scripted fake drive the real app without patching module
globals. It defaults to the real thing, so production behavior is unchanged.

In `api/deps.py`:

```python
def get_config(request: Request) -> ConfigStore:
    return request.app.state.config


def get_models(request: Request) -> ModelManager:
    return request.app.state.models
```

In `api/__init__.py`, `router.include_router(config.router)`.

- [ ] **Step 7: Update the route-count guard**

`backend/tests/test_api.py`: add `config` to the introspected module list and
set `MUTATING_ROUTE_COUNT = 25` (Phase 1's 19 plus this task's six: POST, PATCH
and DELETE on `/config/models`, POST on the test route, PUT on `/config/app`,
PATCH on agent settings). The count is load-bearing — it is what makes the
author-seam test fail loudly rather than silently inspect nothing.

- [ ] **Step 8: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_config_api.py tests/test_api.py -v`
Expected: PASS.

- [ ] **Step 9: Manual check against the real provider — optional, explicit, one call**

Not part of any automated run. With the dev stack up:

```bash
curl -s -X POST localhost:8700/api/config/models -H 'Content-Type: application/json' \
  -d '{"label":"zai","base_url":"https://api.z.ai/api/paas/v4","model":"glm-5.3-flash","api_key_file":"zai.key"}'
curl -s -X POST localhost:8700/api/config/models/zai/test
```

**Run on 2026-09-03; result recorded here rather than left as an
expectation.** The base URL above is correct and the key at `config/zai.key`
is accepted — the call reached z.ai and came back with the provider's own
structured error, not a 401 and not a 404:

```
429 {"error":{"code":"1113","message":"Insufficient balance or no resource package. Please recharge."}}
```

So the config store, the key-file path and the adapter all work end to end
against the real provider; the z.ai account simply has no credit. **Until it
is topped up, every live step in this plan is blocked** — this one and Task
17's smoke. Nothing else is: the automated suite runs against the fake LLM and
the mock provider and spends nothing.

Note for whoever revisits this: a 429 meaning "no balance" will never clear,
so retrying it four times is wasted effort. Telling it apart from a real rate
limit means reading a provider-specific error code (`1113` here), which is
exactly the provider coupling the adapter interface exists to keep out. The
generic behavior is correct; the message now explains itself, which is what
makes the wasted retries diagnosable rather than mysterious.

- [ ] **Step 10: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---
## Task 5: The script executor

Delivers TASK-017. The rails SPEC §11 names — cwd locked to the run folder,
per-script timeout, memory cap, output-size cap — plus the one rule that
outranks all of them: a crashing script is a tool result, not a run failure
(SPEC §5). `run()` never raises for anything the script itself did.

This module is the second and last exception to "only the project store touches
disk", and the exception is narrow: it opens no file and creates no directory.
It spawns a child whose cwd is a run folder the store already made, and
everything that lands there is written by the user's own script.

**Files:**
- Create: `backend/wocai/runtime/__init__.py` (empty), `backend/wocai/runtime/executor.py`
- Modify: `Dockerfile` (dev stage installs the `scripts` extra)
- Test: `backend/tests/test_script_executor.py`

**Interfaces:**
- Consumes: nothing from `wocai`. The three rail values are constructor
  arguments; `main.py` passes `ConfigStore.app_settings().defaults`'s
  `script_timeout_s`, `script_memory_cap_mb` and `script_output_cap_bytes` in.
  Keeping the import direction empty is deliberate — the executor is testable
  with no project, no config and no store.
- Produces:
  - `ScriptResult(exit_code: int | None, stdout: str, stderr: str, duration_s: float, timed_out: bool, killed: bool, stdout_truncated: bool, stderr_truncated: bool, memory_capped: bool)`
  - `ScriptExecutor(*, timeout_s: float, memory_cap_mb: int, output_cap_bytes: int, python: str = sys.executable)`
  - `async ScriptExecutor.run(*, script: Path, cwd: Path, args: Sequence[str] = ()) -> ScriptResult`

  The `run_script` tool in `runtime/tools.py` is the only caller. It supplies an
  already-scope-checked absolute `script` (from `AgentScope.resolve_script`, Task 6)
  and the run folder as `cwd`. The executor validates neither — it is a rail, not
  a gate, and putting a second confinement check here would split the gate in two.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_script_executor.py`:

```python
import asyncio
import os
from pathlib import Path
from textwrap import dedent

import pytest

from wocai.runtime.executor import ScriptExecutor, ScriptResult

posix_only = pytest.mark.skipif(
    os.name != "posix",
    reason="process groups and RLIMIT are posix-only; the container run covers this",
)


@pytest.fixture
def run_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "runs" / "20260902-101500"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def scripts(tmp_path: Path) -> Path:
    """Deliberately not inside the run folder.

    Real scripts come from the agent's workspace or from a stage's scripts/
    folder — never from the folder they run in. Keeping the two apart in the
    fixtures is what lets the cwd test mean something.
    """
    folder = tmp_path / "scripts"
    folder.mkdir()
    return folder


def write_script(scripts: Path, name: str, body: str) -> Path:
    path = scripts / name
    path.write_text(dedent(body).lstrip(), encoding="utf-8")
    return path


def executor(**overrides) -> ScriptExecutor:
    rails = {"timeout_s": 10.0, "memory_cap_mb": 1024, "output_cap_bytes": 8192}
    rails.update(overrides)
    return ScriptExecutor(**rails)


async def test_a_script_runs_in_the_run_folder_not_in_its_own_directory(run_folder, scripts):
    script = write_script(
        scripts,
        "where.py",
        """
        import os
        print(os.getcwd())
        """,
    )
    result = await executor().run(script=script, cwd=run_folder)
    assert result.exit_code == 0
    assert Path(result.stdout.strip()) == run_folder.resolve()


async def test_a_relative_write_from_a_script_lands_in_the_run_folder(run_folder, scripts):
    script = write_script(
        scripts,
        "produce.py",
        """
        from pathlib import Path
        Path("table.csv").write_text("a,b\\n1,2\\n", encoding="utf-8")
        """,
    )
    result = await executor().run(script=script, cwd=run_folder)
    assert result.exit_code == 0
    assert (run_folder / "table.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"


async def test_arguments_reach_the_script(run_folder, scripts):
    script = write_script(
        scripts,
        "argv.py",
        """
        import sys
        print(" ".join(sys.argv[1:]))
        """,
    )
    result = await executor().run(script=script, cwd=run_folder, args=("alpha", "beta"))
    assert result.stdout.strip() == "alpha beta"


async def test_a_crashing_script_is_a_result_not_an_exception(run_folder, scripts):
    """SPEC §5's core rule. The traceback is what the agent reads and reacts to,
    so it must arrive as data — an exception here would end the run instead."""
    script = write_script(
        scripts,
        "boom.py",
        """
        raise ValueError("boom")
        """,
    )
    result = await executor().run(script=script, cwd=run_folder)
    assert isinstance(result, ScriptResult)
    assert result.exit_code == 1
    assert result.killed is False
    assert result.timed_out is False
    assert "ValueError: boom" in result.stderr
    assert "Traceback" in result.stderr


async def test_a_script_that_does_not_exist_is_a_result_not_an_exception(run_folder, scripts):
    """The agent asking to run a file it has not written yet is an ordinary
    mistake with an obvious fix, so it gets the same treatment as a crash."""
    result = await executor().run(script=scripts / "absent.py", cwd=run_folder)
    assert result.exit_code != 0
    assert result.killed is False
    assert "absent.py" in result.stderr


async def test_a_slow_script_is_killed_at_the_timeout(run_folder, scripts):
    script = write_script(
        scripts,
        "slow.py",
        """
        import time
        time.sleep(30)
        """,
    )
    result = await executor(timeout_s=0.5).run(script=script, cwd=run_folder)
    assert result.timed_out is True
    assert result.killed is True
    assert result.exit_code is None
    assert result.duration_s < 10


@posix_only
async def test_a_child_the_script_spawned_does_not_outlive_the_timeout(run_folder, scripts):
    """A timeout that kills only the direct child leaves a grandchild writing
    into the run folder after the tool result said the script stopped.

    The grandchild writes late on purpose: the assertion is about what is still
    alive after the call returned, which a pid check cannot answer — an orphan
    reparented to pytest becomes an unreaped zombie and still answers signal 0.
    """
    script = write_script(
        scripts,
        "spawner.py",
        """
        import subprocess
        import sys
        import time

        subprocess.Popen([
            sys.executable,
            "-c",
            "import time; from pathlib import Path; time.sleep(2); "
            "Path('grandchild.txt').write_text('survivor')",
        ])
        time.sleep(30)
        """,
    )
    result = await executor(timeout_s=0.5).run(script=script, cwd=run_folder)
    assert result.timed_out is True
    await asyncio.sleep(3)
    assert not (run_folder / "grandchild.txt").exists()


async def test_cancelling_the_call_kills_the_script_before_it_propagates(run_folder, scripts):
    """This is what makes the run-cancel API honest: "cancelled" must not mean
    "a script is still writing files"."""
    script = write_script(
        scripts,
        "late.py",
        """
        import time
        from pathlib import Path

        time.sleep(2)
        Path("wrote-after-cancel.txt").write_text("still alive", encoding="utf-8")
        """,
    )
    task = asyncio.create_task(executor().run(script=script, cwd=run_folder))
    await asyncio.sleep(0.5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(3)
    assert not (run_folder / "wrote-after-cancel.txt").exists()


async def test_a_chatty_script_is_truncated_and_does_not_deadlock(run_folder, scripts):
    """A pipe buffer is about 64 KiB. An implementation that waits for exit
    before reading deadlocks on this script forever; the outer wait_for is that
    deadlock's tripwire, and the script prints far past both the cap and the
    buffer so the test cannot pass by accident."""
    script = write_script(
        scripts,
        "chatty.py",
        """
        for i in range(20000):
            print(f"line {i} " + "x" * 40)
        """,
    )
    result = await asyncio.wait_for(
        executor(output_cap_bytes=4096, timeout_s=30).run(script=script, cwd=run_folder),
        timeout=45,
    )
    assert result.exit_code == 0
    assert result.stdout_truncated is True
    assert result.stderr_truncated is False
    assert "truncated" in result.stdout
    assert len(result.stdout.encode("utf-8")) < 4096 + 200


async def test_stderr_is_capped_on_its_own(run_folder, scripts):
    script = write_script(
        scripts,
        "noisy.py",
        """
        import sys

        for i in range(20000):
            print(f"warn {i} " + "y" * 40, file=sys.stderr)
        print("done")
        """,
    )
    result = await executor(output_cap_bytes=4096, timeout_s=30).run(
        script=script, cwd=run_folder
    )
    assert result.exit_code == 0
    assert result.stderr_truncated is True
    assert result.stdout_truncated is False
    assert result.stdout.strip() == "done"


async def test_the_child_environment_carries_no_wocai_or_proxy_variables(
    run_folder, scripts, monkeypatch
):
    """The child gets an allowlist, so nothing the backend happens to hold —
    roots, a key someone exported, a corporate proxy — is inherited."""
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", "/data/projects")
    monkeypatch.setenv("WOCAI_ASSISTANT_KEY", "sk-must-not-leak")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    monkeypatch.setenv("NO_PROXY", "localhost")
    script = write_script(
        scripts,
        "env.py",
        """
        import os
        for name in sorted(os.environ):
            print(name)
        """,
    )
    result = await executor().run(script=script, cwd=run_folder)
    names = result.stdout.split()
    assert [n for n in names if n.upper().startswith("WOCAI_")] == []
    assert [n for n in names if "PROXY" in n.upper()] == []
    assert "sk-must-not-leak" not in result.stdout
    assert "PATH" in names
    assert "PYTHONUNBUFFERED" in names


async def test_the_result_says_whether_the_memory_cap_was_actually_applied(run_folder, scripts):
    """`memory_capped` is a claim about this platform, not a setting echoed
    back. RLIMIT does not exist off posix, and the report must not pretend."""
    script = write_script(scripts, "quiet.py", "print('ok')")
    result = await executor().run(script=script, cwd=run_folder)
    assert result.memory_capped is (os.name == "posix")


@posix_only
async def test_a_runaway_allocation_dies_under_the_memory_cap(run_folder, scripts):
    script = write_script(
        scripts,
        "greedy.py",
        """
        blocks = []
        while True:
            blocks.append(bytearray(64 * 1024 * 1024))
        """,
    )
    result = await executor(memory_cap_mb=256, timeout_s=30).run(
        script=script, cwd=run_folder
    )
    assert result.timed_out is False
    assert result.exit_code != 0
    assert "MemoryError" in result.stderr


@posix_only
async def test_the_curated_libraries_import_under_the_default_cap(run_folder, scripts):
    """The cap's canary, and the reason the child's environment pins the thread
    variables.

    RLIMIT_AS charges reserved address space, not memory in use, so a library
    that reserves a per-thread arena it never touches can be killed by a limit
    it never came near. If this test fails the cap is wrong, not the libraries:
    raise the default or turn the cap off. Shipping a rail that breaks the
    software the product installs for scripts to use is worse than shipping no
    rail.
    """
    pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    script = write_script(
        scripts,
        "libs.py",
        """
        import openpyxl
        import pandas

        print(int(pandas.DataFrame({"a": [1, 2]}).sum()["a"]))
        print(openpyxl.Workbook().active.title)
        """,
    )
    result = await executor(memory_cap_mb=1024, timeout_s=120).run(
        script=script, cwd=run_folder
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.split() == ["3", "Sheet"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_script_executor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.runtime'` (a
collection error; 0 tests run).

Note for Step 4: the curated-library canary needs pandas and openpyxl inside the
image. Step 3b changes the `Dockerfile`; the image must be rebuilt before Step 4,
or that test skips through `importorskip` and the rail ships untested against
the libraries it governs.

- [ ] **Step 3: Write the implementation**

**3a — the executor.**

`backend/wocai/runtime/__init__.py`: empty file.

`backend/wocai/runtime/executor.py`:

```python
"""Run one Python script for the agent's `run_script` tool.

The rails are SPEC §11's: cwd locked to the run folder, per-script timeout,
memory cap, output-size cap, scrubbed environment. What they are not is a
sandbox. Scripts run inside this container as the same non-root `wocai` user as
the app, with the same filesystem view — including `/data/config`, where the
model API keys live. A script the agent writes can therefore read any key on
this machine. SPEC §11 accepts that for v1 ("scripts are not further isolated
from the container ... Wocai v1 trusts its single user") and §16 defers real
isolation. It is stated here rather than left implicit, because a rail
advertised as confinement that is not one is worse than no rail at all.

This module is the one sanctioned exception to "only the project store touches
disk" (.claude/rules/rules.md), and the exception is narrow: it opens no file,
creates no directory and renames nothing. It spawns a child whose cwd is a run
folder the store already created, and every byte that lands there is written by
the user's own script.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import BaseModel

if os.name == "posix":
    # Windows has no `resource` module. Imported conditionally rather than
    # guarded at the call site so the absence is visible at the top of the file.
    import resource

_CHUNK_BYTES = 8192
# How long a signalled process gets before the next, harder signal.
_KILL_GRACE_S = 2.0
# How long the pipes get to reach EOF after the process is gone. A grandchild
# that inherited them can hold them open forever, so this wait is bounded and
# ends in a group kill rather than in hope.
_DRAIN_GRACE_S = 5.0


class ScriptResult(BaseModel):
    """What the loop is told. Every field is an observation, never a setting."""

    exit_code: int | None
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    killed: bool
    stdout_truncated: bool
    stderr_truncated: bool
    memory_capped: bool


class _Capture:
    """Accumulate up to `cap` bytes while still draining the pipe.

    Two requirements pull in opposite directions. A chatty script must not be
    able to fill a 64 KiB pipe buffer and deadlock against a reader that
    stopped reading, so the pump always reads. And the loop must not be fed a
    megabyte of output, so the accumulator stops growing. Reading and keeping
    are therefore separate decisions.

    The bytes live here rather than in the pump coroutine's locals so that
    partial output survives: on timeout or cancellation the pump task is
    cancelled, and whatever the script managed to say before it died is the
    most useful thing the agent can be told.
    """

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.seen = 0
        self._kept = bytearray()

    def feed(self, chunk: bytes) -> None:
        self.seen += len(chunk)
        room = self.cap - len(self._kept)
        if room > 0:
            self._kept += chunk[:room]

    @property
    def truncated(self) -> bool:
        return self.seen > self.cap

    def text(self) -> str:
        # errors="replace": a script printing raw bytes is an ordinary accident
        # for an agent to have, and it must produce a tool result rather than a
        # UnicodeDecodeError inside the runtime.
        out = self._kept.decode("utf-8", errors="replace")
        if self.truncated:
            out += (
                f"\n[wocai: output truncated — {self.seen} bytes produced, "
                f"first {self.cap} kept]\n"
            )
        return out


async def _pump(stream: asyncio.StreamReader, capture: _Capture) -> None:
    while True:
        chunk = await stream.read(_CHUNK_BYTES)
        if not chunk:
            return
        capture.feed(chunk)


def _memory_cap_hook(memory_cap_mb: int) -> Callable[[], None] | None:
    """Apply RLIMIT_AS in the child, between fork and exec.

    RLIMIT_AS caps virtual address space, which is the only cap `setrlimit` can
    actually enforce here: Linux has ignored RLIMIT_RSS since 2.4.30, and a
    real resident-set limit needs a cgroup this container's non-root user
    cannot write. Address space over-counts — every arena a library reserves
    and never touches is charged in full — which is why `_child_env` pins the
    thread-pool variables and why the default cap is generous.

    `preexec_fn` forces a fork instead of posix_spawn and is documented as
    unsafe in a threaded process. The work it does is one `setrlimit`, which is
    async-signal-safe, and there is no other hook that runs after fork and
    before exec.
    """
    if memory_cap_mb <= 0:
        return None
    limit = memory_cap_mb * 1024 * 1024

    def apply() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

    return apply


class ScriptExecutor:
    """Spawn a script under the SPEC §11 rails and report what happened.

    `run` never raises for anything the script did — a crash, a non-zero exit,
    a missing file, an exhausted memory cap and a timeout all come back as a
    `ScriptResult`. It raises only for infrastructure breakage: a `cwd` that
    does not exist or an interpreter that cannot be started are the caller's
    bugs, not the agent's, and hiding them in a tool result would send the
    agent off debugging its own script for someone else's mistake.
    """

    def __init__(
        self,
        *,
        timeout_s: float,
        memory_cap_mb: int,
        output_cap_bytes: int,
        python: str = sys.executable,
    ) -> None:
        self.timeout_s = timeout_s
        self.memory_cap_mb = memory_cap_mb
        self.output_cap_bytes = output_cap_bytes
        self.python = python

    async def run(
        self, *, script: Path, cwd: Path, args: Sequence[str] = ()
    ) -> ScriptResult:
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            self.python,
            str(script),
            *args,
            cwd=str(cwd),
            env=self._child_env(),
            # No stdin: a script that blocks on input would otherwise burn the
            # whole timeout waiting for a human who is not there.
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **self._spawn_options(),
        )
        assert proc.stdout is not None and proc.stderr is not None  # PIPE was requested

        out = _Capture(self.output_cap_bytes)
        err = _Capture(self.output_cap_bytes)
        # return_exceptions: a pipe broken by a group kill is an expected end,
        # not something to surface over the script's own output.
        pumps = asyncio.gather(
            _pump(proc.stdout, out), _pump(proc.stderr, err), return_exceptions=True
        )

        timed_out = False
        killed = False
        try:
            try:
                await asyncio.wait_for(proc.wait(), self.timeout_s)
            except TimeoutError:
                timed_out = True
                killed = True
                await self._kill_group(proc)
            try:
                # wait_for cancels the pumps on expiry; the captures keep what
                # they already hold, which is why the bytes live there.
                await asyncio.wait_for(pumps, _DRAIN_GRACE_S)
            except TimeoutError:
                # The process is gone but something still holds its pipes — an
                # orphaned grandchild. Kill the group to close them.
                killed = True
                await self._kill_group(proc)
        except asyncio.CancelledError:
            # Cancellation is the run-cancel API's honesty guarantee: when the
            # caller is told a run stopped, no script of that run may still be
            # writing files. Kill first, propagate second.
            killed = True
            await self._kill_group(proc)
            pumps.cancel()
            raise

        return ScriptResult(
            # A killed process reports -SIGKILL as its return code, which reads
            # like a script's own exit status and is not one. None says "there
            # was no exit" instead of inviting the loop to interpret it.
            exit_code=None if killed else proc.returncode,
            stdout=out.text(),
            stderr=err.text(),
            duration_s=round(time.monotonic() - started, 3),
            timed_out=timed_out,
            killed=killed,
            stdout_truncated=out.truncated,
            stderr_truncated=err.truncated,
            memory_capped=os.name == "posix" and self.memory_cap_mb > 0,
        )

    def _spawn_options(self) -> dict[str, object]:
        """Posix-only spawn options, passed conditionally because neither is
        portable and neither has an honest Windows equivalent.

        `start_new_session` makes the child a session leader, so its pid is also
        its process-group id and one `killpg` reaches everything it spawned. On
        Windows there is no group kill and no RLIMIT; the container is Linux and
        is the sanctioned runtime, and `memory_capped` reports the difference
        rather than papering over it.
        """
        if os.name != "posix":
            return {}
        return {
            "start_new_session": True,
            "preexec_fn": _memory_cap_hook(self.memory_cap_mb),
        }

    def _child_env(self) -> dict[str, str]:
        """An allowlist, not a filter.

        The backend's environment carries the WOCAI_* roots and, on a machine
        behind a proxy, HTTP_PROXY and its relatives. None of it is a script's
        business, and a deny-list would need extending every time a new variable
        appears. Building the child's environment from nothing means anything
        not named here is gone by construction.

        The thread variables are not tuning. OpenBLAS reserves a large virtual
        arena per worker thread at import time and glibc reserves 64 MB per
        malloc arena, while RLIMIT_AS charges reserved address space whether or
        not it is touched; left at a big host's core count, `import pandas`
        alone can pass a 1 GB cap. Pinning them is what lets the cap stay both
        switched on and generous.
        """
        parent = os.environ
        env = {
            "PATH": parent.get("PATH", "/usr/local/bin:/usr/local/sbin:/usr/bin:/bin"),
            "HOME": parent.get("HOME", "/tmp"),
            "LANG": parent.get("LANG", "C.UTF-8"),
            # Unbuffered, so a script that dies mid-way still shows what it had
            # printed — the agent debugs from that output.
            "PYTHONUNBUFFERED": "1",
            # No .pyc litter in the workspace or the run folder; those folders
            # are a human-readable trail, not a build directory.
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MALLOC_ARENA_MAX": "2",
        }
        if os.name == "nt":
            # CPython will not start on Windows without SystemRoot. Host runs of
            # this suite are a convenience, but they must not fail here.
            for name in ("SYSTEMROOT", "TEMP"):
                value = parent.get(name)
                if value:
                    env[name] = value
        return env

    async def _kill_group(self, proc: asyncio.subprocess.Process) -> None:
        """SIGTERM the group, wait a moment, then SIGKILL what is left.

        The group, not the process: a script that spawned children — a second
        interpreter, a shell pipeline — must leave no survivor writing into the
        run folder after this call returns.
        """
        if proc.returncode is not None:
            return
        self._signal_group(proc, hard=False)
        if await self._settled(proc):
            return
        self._signal_group(proc, hard=True)
        await self._settled(proc)

    def _signal_group(self, proc: asyncio.subprocess.Process, *, hard: bool) -> None:
        try:
            if os.name == "posix":
                # start_new_session made the child a group leader, so its pid is
                # the group id. Signalling proc.pid directly avoids a getpgid
                # round-trip that can race the process's own exit.
                os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            # It finished between the check and the signal. Nothing to kill.
            pass

    @staticmethod
    async def _settled(proc: asyncio.subprocess.Process) -> bool:
        """Wait out the grace period and report whether the process is gone.

        Shielded because this also runs on the cancellation path, where an
        unshielded await is cancelled at once and would leave the process alive
        — the exact outcome the kill exists to prevent. The shielded waiter
        outlives a second cancellation and still reaps the child.
        """
        waiter = asyncio.ensure_future(proc.wait())
        try:
            await asyncio.wait_for(asyncio.shield(waiter), _KILL_GRACE_S)
        except (TimeoutError, asyncio.CancelledError):
            pass
        return proc.returncode is not None
```

**3b — the curated script libraries in the dev image.**

Agent scripts import from a fixed, curated set (pandas, openpyxl, Pillow,
pypdf). An earlier task added them to `backend/pyproject.toml` as a `scripts`
extra; the dev image must install it, or the memory cap's canary cannot run and
the rail ships untested against the software it must not break.

In `Dockerfile`, the dev stage's install line becomes:

```dockerfile
COPY backend/pyproject.toml ./pyproject.toml
RUN mkdir -p wocai && touch wocai/__init__.py \
    && pip install --no-cache-dir -e ".[dev,scripts]"
```

This adds roughly 200 MB and a couple of minutes to the image build. That is the
price of testing the rail against the libraries it governs, on the same
interpreter the scripts use (`python: str = sys.executable`).

**Phase 5 note (TASK-041):** the production image must install the same
`scripts` extra. If it does not, a script that works in dev fails in production
with `ModuleNotFoundError` — the worst kind of drift, because the agent will
dutifully set about debugging its own perfectly good code. Carry this into
TASK-041's checklist.

Rebuild before Step 4:

Run: `docker compose -f docker-compose.dev.yml build backend`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_script_executor.py -v`
Expected: PASS, all 14, nothing skipped — the container is Linux and has the
curated libraries. On a Windows host the same file passes with 3 skips
(`test_a_child_the_script_spawned_does_not_outlive_the_timeout`,
`test_a_runaway_allocation_dies_under_the_memory_cap`,
`test_the_curated_libraries_import_under_the_default_cap`).

**If the curated-library canary fails**, stop and report it rather than
loosening the assertion. The remedies, best first:

1. Raise `Defaults.script_memory_cap_mb` until it passes with headroom, and
   record the observed import footprint in `.docs/`. A generous cap still stops
   a runaway `while True: allocate`, which is the only failure mode this cap
   realistically catches.
2. Turn the cap off (`script_memory_cap_mb = 0` is already supported, and
   `memory_capped` then honestly reports `False`).

Do **not** reach for `RLIMIT_RSS`: Linux has ignored it since 2.4.30, so it
would advertise a cap that does nothing — worse than no cap. Real resident-set
limiting needs cgroup v2 `memory.max`, which the non-root container user cannot
write and which would make the executor depend on the host's cgroup delegation.
That is out of scope for v1 and would need a SPEC §11 amendment first.

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: the whole suite green.

---

## Task 6: Agent scope enforcement

Delivers the gate half of TASK-019; the six tools themselves come next. SPEC §5
gives the agent Claude-Code-level freedom inside its workspace and run folder
and nothing outside them, and this is where that sentence becomes a decision.
Every path any agent tool receives passes through one of these three methods
before it can become a filesystem operation, and a path that does not belong to
the agent never leaves here as a `Path`.

**Prerequisite:** `wocai.store.runstate.RUNTIME_OWNED`
(`frozenset({"run.json", "run-report.md", "run.log"})`) from the run-state task.
If that module does not exist yet, stop and do that task first — do not re-spell
the constant here. Two spellings of "the run owns this file" drift, and the
drift is silent until an agent overwrites its own run report.

**Files:**
- Create: `backend/wocai/runtime/scope.py`
- Test: `backend/tests/test_agent_scope.py`

**Interfaces:**
- Consumes: `wocai.store.paths.PathError`, `resolve_in_project`,
  `assert_writable`, `validate_segment`; `wocai.store.runstate.RUNTIME_OWNED`.
- Produces:
  - `AgentScope(*, project_root: Path, agent: str, run_id: str, inputs: tuple[str, ...] = (), upstream: tuple[str, ...] = ())`
  - `AgentScope.resolve_read(relpath: str) -> Path`
  - `AgentScope.resolve_write(relpath: str) -> Path`
  - `AgentScope.resolve_script(relpath: str) -> Path`
  - `AgentScope.readable_roots() -> tuple[str, ...]`
  - `AgentScope.with_inputs(inputs: tuple[str, ...]) -> AgentScope` — a copy
    granting a different set of wired inputs, which resume needs because it
    re-resolves wiring (delta E). Task 7's `AgentToolset.with_inputs` and
    Task 10's resume path both call it.
  - the `out_of_scope` error code, which `runtime/tools.py` turns into a tool
    result and `api/runs.py` maps onto the Phase 1 error envelope.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_agent_scope.py`:

```python
import os
from pathlib import Path

import pytest

from wocai.runtime.scope import AgentScope
from wocai.store.layout import agent_dir, workflow_dir
from wocai.store.paths import PathError

AGENT = "extractor"
RUN_ID = "20260902-101500"
PRIOR_RUN = "20260902-090000"
OTHER_AGENT = "classifier"
OTHER_RUN = "20260901-120000"

WORKSPACE = f"agents/{AGENT}/workspace"
RUN = f"agents/{AGENT}/runs/{RUN_ID}"
WORKFLOW = f"agents/{AGENT}/workflow"
UPSTREAM = f"agents/{OTHER_AGENT}/runs/{OTHER_RUN}/table.csv"

posix_only = pytest.mark.skipif(
    os.name != "posix",
    reason="symlink creation needs privileges on Windows; the container run covers this",
)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "projects" / "demo"
    for folder in (
        "files",
        "history",
        WORKSPACE,
        RUN,
        f"agents/{AGENT}/runs/{PRIOR_RUN}",
        f"{WORKFLOW}/10-extract/scripts",
        f"agents/{OTHER_AGENT}/workspace",
        f"agents/{OTHER_AGENT}/runs/{OTHER_RUN}",
    ):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for relpath, text in {
        "canvas.json": "{}",
        "history/log.jsonl": "",
        "files/spec.pdf": "wired",
        "files/helper.py": "print('wired')",
        "files/other.pdf": "not wired",
        "files/evil.py": "print('not wired')",
        f"agents/{AGENT}/soul.md": "who I am",
        f"{WORKSPACE}/notes.md": "scratch",
        f"{WORKSPACE}/tool.py": "print('mine')",
        f"{RUN}/draft.md": "draft",
        f"{RUN}/fix.py": "print('run-local')",
        f"{RUN}/run-report.md": "# report",
        f"agents/{AGENT}/runs/{PRIOR_RUN}/prior.txt": "older run",
        f"{WORKFLOW}/10-extract/rules.md": "stage rules",
        f"{WORKFLOW}/10-extract/scripts/extract.py": "print('stage')",
        f"agents/{OTHER_AGENT}/soul.md": "someone else",
        f"agents/{OTHER_AGENT}/workspace/tool.py": "print('theirs')",
        UPSTREAM: "a,b\n1,2\n",
        f"agents/{OTHER_AGENT}/runs/{OTHER_RUN}/other.csv": "not wired",
    }.items():
        (root / relpath).write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def scope(project: Path) -> AgentScope:
    return AgentScope(
        project_root=project,
        agent=AGENT,
        run_id=RUN_ID,
        inputs=("files/spec.pdf", "files/helper.py"),
        upstream=(UPSTREAM,),
    )


# -- reads ----------------------------------------------------------------


@pytest.mark.parametrize(
    "relpath",
    [
        f"{WORKSPACE}/notes.md",
        f"{WORKSPACE}/deeper/nested.md",
        RUN,
        f"{RUN}/draft.md",
        f"{RUN}/run-report.md",
        "files/spec.pdf",
        "files/helper.py",
        UPSTREAM,
        f"{WORKFLOW}/10-extract/rules.md",
        f"{WORKFLOW}/10-extract/scripts/extract.py",
    ],
)
def test_the_agent_reads_its_own_scope(scope, project, relpath):
    assert scope.resolve_read(relpath) == (project / relpath).resolve()


@pytest.mark.parametrize(
    "relpath,code",
    [
        # Another agent's everything.
        (f"agents/{OTHER_AGENT}/workspace/tool.py", "out_of_scope"),
        (f"agents/{OTHER_AGENT}/soul.md", "out_of_scope"),
        # The wired upstream file is granted; the folder around it is not. That
        # folder is another agent's debugging trail, and one file was wired.
        (f"agents/{OTHER_AGENT}/runs/{OTHER_RUN}/other.csv", "out_of_scope"),
        # A different run of this same agent. Finished runs are records, and an
        # agent rummaging in them makes a run's result depend on its history.
        (f"agents/{AGENT}/runs/{PRIOR_RUN}/prior.txt", "out_of_scope"),
        # In files/, but not wired in. Being on the canvas is not being wired.
        ("files/other.pdf", "out_of_scope"),
        # The agent's own soul.md: already in the stage context, so the scope
        # grants nothing extra.
        (f"agents/{AGENT}/soul.md", "out_of_scope"),
        ("canvas.json", "out_of_scope"),
        ("history/log.jsonl", "out_of_scope"),
        # The first gate answers these, and its own code says so. Relabelling
        # them out_of_scope would hide which gate did the work.
        ("../escape.txt", "path_outside_project"),
        (f"{WORKSPACE}/../../../escape.txt", "path_outside_project"),
        ("/etc/passwd", "path_outside_project"),
    ],
)
def test_every_read_outside_the_scope_is_refused(scope, relpath, code):
    with pytest.raises(PathError) as exc:
        scope.resolve_read(relpath)
    assert exc.value.code == code


# -- writes ---------------------------------------------------------------


@pytest.mark.parametrize(
    "relpath",
    [
        f"{WORKSPACE}/notes.md",
        f"{WORKSPACE}/attempt-3/parse.py",
        f"{RUN}/draft.md",
        f"{RUN}/outputs/table.csv",
        # Only the top of the run folder is runtime-owned; a nested file that
        # happens to share a name is the agent's own.
        f"{RUN}/notes/run.log",
    ],
)
def test_the_agent_writes_inside_its_workspace_and_run_folder(scope, project, relpath):
    assert scope.resolve_write(relpath) == (project / relpath).resolve()


@pytest.mark.parametrize(
    "relpath,code",
    [
        (f"agents/{OTHER_AGENT}/workspace/tool.py", "out_of_scope"),
        (f"agents/{OTHER_AGENT}/runs/{OTHER_RUN}/table.csv", "out_of_scope"),
        (f"agents/{AGENT}/runs/{PRIOR_RUN}/prior.txt", "out_of_scope"),
        # Read scope is wider than write scope: a wired input is readable and
        # never writable, or a run would edit its own inputs under the user.
        ("files/spec.pdf", "out_of_scope"),
        ("files/new-output.csv", "out_of_scope"),
        ("", "out_of_scope"),
        ("canvas.json", "out_of_scope"),
        ("history/log.jsonl", "out_of_scope"),
        # Stage-attached scripts are design, not scratch (SPEC §5). To change
        # one mid-run the agent copies it into its workspace.
        (f"{WORKFLOW}/10-extract/scripts/extract.py", "out_of_scope"),
        (f"{WORKFLOW}/10-extract/rules.md", "out_of_scope"),
        # The run's own record. An agent that can rewrite these can make the
        # report say something the run did not do.
        (f"{RUN}/run.json", "out_of_scope"),
        (f"{RUN}/run-report.md", "out_of_scope"),
        (f"{RUN}/run.log", "out_of_scope"),
        # projects/ is a Windows bind mount, where these are the same files.
        (f"{RUN}/RUN.LOG", "out_of_scope"),
        (f"{RUN}/Run-Report.md", "out_of_scope"),
        ("../escape.txt", "path_outside_project"),
        ("/etc/passwd", "path_outside_project"),
    ],
)
def test_every_write_outside_the_scope_is_refused(scope, relpath, code):
    with pytest.raises(PathError) as exc:
        scope.resolve_write(relpath)
    assert exc.value.code == code


# -- execution ------------------------------------------------------------


@pytest.mark.parametrize(
    "relpath",
    [
        f"{WORKSPACE}/tool.py",
        f"{RUN}/fix.py",
        f"{WORKFLOW}/10-extract/scripts/extract.py",
    ],
)
def test_the_agent_runs_its_own_and_its_stages_scripts(scope, project, relpath):
    assert scope.resolve_script(relpath) == (project / relpath).resolve()


@pytest.mark.parametrize(
    "relpath,code",
    [
        # Readable, not executable. Execute scope is narrower than read scope on
        # purpose: a .py in files/ is a user's file, not this agent's tool.
        ("files/helper.py", "out_of_scope"),
        ("files/evil.py", "out_of_scope"),
        # In the agent's own workflow, but not in a stage's scripts/ folder.
        (f"{WORKFLOW}/10-extract/rules.md", "out_of_scope"),
        (f"agents/{OTHER_AGENT}/workspace/tool.py", "out_of_scope"),
        (f"agents/{OTHER_AGENT}/workflow/10-x/scripts/theirs.py", "out_of_scope"),
        (f"agents/{AGENT}/runs/{PRIOR_RUN}/prior.txt", "out_of_scope"),
        ("../escape.py", "path_outside_project"),
        ("/bin/sh", "path_outside_project"),
    ],
)
def test_every_script_outside_the_execute_scope_is_refused(scope, relpath, code):
    with pytest.raises(PathError) as exc:
        scope.resolve_script(relpath)
    assert exc.value.code == code


# -- symlinks: the case the first gate cannot see -------------------------


@posix_only
def test_a_symlink_that_stays_in_the_project_but_leaves_the_scope_is_refused(project, scope):
    """resolve_in_project is happy with this path — it never leaves the project.

    Containment is therefore checked on the resolved path, not on the string the
    agent supplied: a link is a second name for somewhere else, and the scope is
    about where a path ends up.
    """
    os.symlink(project / "files", project / WORKSPACE / "peek", target_is_directory=True)
    with pytest.raises(PathError) as exc:
        scope.resolve_read(f"{WORKSPACE}/peek/other.pdf")
    assert exc.value.code == "out_of_scope"


@posix_only
def test_a_symlink_into_another_agents_folder_is_refused(project, scope):
    os.symlink(
        project / "agents" / OTHER_AGENT,
        project / WORKSPACE / "them",
        target_is_directory=True,
    )
    with pytest.raises(PathError) as exc:
        scope.resolve_read(f"{WORKSPACE}/them/soul.md")
    assert exc.value.code == "out_of_scope"


@posix_only
def test_a_symlinked_write_out_of_the_workspace_is_refused(project, scope):
    os.symlink(project / "files", project / WORKSPACE / "out", target_is_directory=True)
    with pytest.raises(PathError) as exc:
        scope.resolve_write(f"{WORKSPACE}/out/table.csv")
    assert exc.value.code == "out_of_scope"


@posix_only
def test_a_link_to_a_wired_input_is_allowed_because_the_grant_is_the_file(project, scope):
    """The mirror image, and the proof that the check is about the destination
    rather than about links: the mechanism that refuses a link out of the scope
    must accept one that lands on a file the agent was given."""
    os.symlink(project / "files" / "spec.pdf", project / WORKSPACE / "input.pdf")
    assert scope.resolve_read(f"{WORKSPACE}/input.pdf") == (
        project / "files" / "spec.pdf"
    ).resolve()


# -- the refusal message --------------------------------------------------


def test_a_refusal_names_what_the_agent_may_reach_instead(scope):
    """The message goes back into the loop as a tool result. SPEC §5's
    self-recovery only works if the agent is told enough to correct itself:
    "denied" makes it guess, "denied, and here is what you may read" makes it
    act."""
    with pytest.raises(PathError) as exc:
        scope.resolve_read("files/other.pdf")
    message = exc.value.message
    assert "files/other.pdf" in message
    assert f"{WORKSPACE}/" in message
    assert f"{RUN}/" in message
    assert f"{WORKFLOW}/" in message
    assert "files/spec.pdf" in message
    assert UPSTREAM in message


def test_a_write_refusal_names_only_the_writable_roots(scope):
    with pytest.raises(PathError) as exc:
        scope.resolve_write("files/table.csv")
    message = exc.value.message
    assert f"{WORKSPACE}/" in message
    assert f"{RUN}/" in message
    # Naming a read-only root in a write refusal walks the agent straight back
    # into the same wall.
    assert f"{WORKFLOW}/" not in message
    assert "files/spec.pdf" not in message


def test_a_runtime_owned_refusal_points_at_the_tool_that_does_the_job(scope):
    with pytest.raises(PathError) as exc:
        scope.resolve_write(f"{RUN}/run-report.md")
    assert "finish_stage" in exc.value.message
    assert "fail_stage" in exc.value.message


# -- roots and construction -----------------------------------------------


def test_readable_roots_lists_the_folders_then_the_exact_files(scope):
    assert scope.readable_roots() == (
        f"{WORKSPACE}/",
        f"{RUN}/",
        f"{WORKFLOW}/",
        "files/spec.pdf",
        "files/helper.py",
        UPSTREAM,
    )


def test_the_scope_roots_match_the_store_layout(project, scope):
    """scope.py spells the agent folder convention as project-relative strings
    and layout.py spells it as Paths. Pinned so the two cannot drift apart."""
    assert scope.resolve_read(WORKSPACE) == (agent_dir(project, AGENT) / "workspace").resolve()
    assert scope.resolve_read(WORKFLOW) == workflow_dir(project, AGENT).resolve()


@pytest.mark.parametrize("bad_agent", ["../evil", "a/b", "", "..", "con"])
def test_an_unsafe_agent_name_is_refused_at_construction(project, bad_agent):
    with pytest.raises(PathError) as exc:
        AgentScope(project_root=project, agent=bad_agent, run_id=RUN_ID)
    assert exc.value.code == "invalid_name"


@pytest.mark.parametrize("bad_run", ["../evil", "a/b", ".."])
def test_an_unsafe_run_id_is_refused_at_construction(project, bad_run):
    with pytest.raises(PathError):
        AgentScope(project_root=project, agent=AGENT, run_id=bad_run)


@pytest.mark.parametrize("bad_input", ["../../secrets.env", "/etc/passwd"])
def test_a_wired_file_outside_the_project_is_refused_at_construction(project, bad_input):
    """Fail closed at construction rather than at first use: a scope that cannot
    be built is a run that never starts, which is a far clearer failure than a
    tool call refused halfway through stage 20."""
    with pytest.raises(PathError):
        AgentScope(
            project_root=project, agent=AGENT, run_id=RUN_ID, inputs=(bad_input,)
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_agent_scope.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.runtime.scope'` (a
collection error; 0 tests run).

If it fails instead with `No module named 'wocai.store.runstate'`, the run-state
task named in the prerequisite has not landed. Do that one first.

- [ ] **Step 3: Write the implementation**

`backend/wocai/runtime/scope.py`:

```python
"""What an agent may reach, and with which verb.

Two gates, in this order, always. `resolve_in_project` first, so `..`, absolute
paths, names illegal on the Windows bind mount and symlinks leaving the project
are refused by the gate Phase 1 already over-tested. Then containment of the
*resolved* path inside the *resolved* allowed roots — the case the first gate
cannot see, because a symlink in the workspace pointing at `files/` never leaves
the project and is still outside this agent's scope. A path is in scope because
of where it ends up, not because of how it was spelled.

Three verbs, deliberately not one. Read is the widest: workspace, run folder,
own workflow, plus the exact files this run was wired. Write is workspace and
run folder. Execute is narrower than read on purpose — a `.py` sitting in
`files/` is the user's file, not this agent's tool, and a stage's `scripts/`
folder is runnable but never writable (SPEC §5: stage-attached scripts "are
design, not scratch"; to change one mid-run the agent copies it into its
workspace).

Refusals name the roots the agent may use instead. That is not politeness. The
message goes back into the loop as a tool result, and SPEC §5's self-recovery
only works if the agent is told enough to correct itself.
"""

from __future__ import annotations

from pathlib import Path

from wocai.store.paths import (
    PathError,
    assert_writable,
    resolve_in_project,
    validate_segment,
)
from wocai.store.runstate import RUNTIME_OWNED

# Folded for the same reason paths.py folds its store-owned names: projects/ is
# a Windows bind mount, where "RUN.LOG" and "run.log" are one file, so a
# case-sensitive check here is a way to overwrite the run's own log.
_RUNTIME_OWNED_FOLDED = frozenset(name.casefold() for name in RUNTIME_OWNED)


def _within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


class AgentScope:
    """The allowed roots of one agent, in one run. Fails closed."""

    def __init__(
        self,
        *,
        project_root: Path,
        agent: str,
        run_id: str,
        inputs: tuple[str, ...] = (),
        upstream: tuple[str, ...] = (),
    ) -> None:
        # The agent name and the run id become path segments. Validating them
        # here means a malformed one cannot start a run at all, instead of
        # surfacing as a refused tool call halfway through a later stage.
        validate_segment(agent)
        validate_segment(run_id)

        self.project_root = project_root.resolve()
        self.agent = agent
        self.run_id = run_id

        # The folder convention is layout.py's; these are its project-relative
        # spelling, which is what the agent sees in guidance and in refusals.
        # test_the_scope_roots_match_the_store_layout pins the two together.
        self._workspace_rel = f"agents/{agent}/workspace"
        self._run_rel = f"agents/{agent}/runs/{run_id}"
        self._workflow_rel = f"agents/{agent}/workflow"

        self._workspace = resolve_in_project(self.project_root, self._workspace_rel)
        self._run = resolve_in_project(self.project_root, self._run_rel)
        self._workflow = resolve_in_project(self.project_root, self._workflow_rel)

        # Wired inputs and upstream outputs are granted as exact files, never as
        # folders. An upstream output lives in another agent's run folder, which
        # is otherwise closed: granting the folder would hand over that agent's
        # whole debugging trail along with the one file that was wired.
        self._input_rels = tuple(inputs)
        self._upstream_rels = tuple(upstream)
        self._granted = frozenset(
            resolve_in_project(self.project_root, rel) for rel in (*inputs, *upstream)
        )

    def with_inputs(self, inputs: tuple[str, ...]) -> "AgentScope":
        """A copy granting a different set of wired input files.

        Resume re-resolves wiring (SPEC §6's repair flow fixes a bad input and
        re-runs from the failed stage), so the scope for the retried stage is
        not the scope the run started with. Returning a new object rather than
        mutating this one keeps a scope immutable for the stage it was built
        for — a scope that can widen underneath a running stage is not a gate.
        """
        return AgentScope(
            project_root=self.project_root,
            agent=self.agent,
            run_id=self.run_id,
            inputs=inputs,
            upstream=self._upstream_rels,
        )

    # -- resolution ---------------------------------------------------

    def resolve_read(self, relpath: str) -> Path:
        resolved = resolve_in_project(self.project_root, relpath)
        if resolved in self._granted:
            return resolved
        if any(
            _within(resolved, root)
            for root in (self._workspace, self._run, self._workflow)
        ):
            return resolved
        raise self._refuse(relpath, "read", self.readable_roots())

    def resolve_write(self, relpath: str) -> Path:
        resolved = resolve_in_project(self.project_root, relpath)
        if not any(_within(resolved, root) for root in (self._workspace, self._run)):
            raise self._refuse(relpath, "write", self._writable_roots())
        if (
            resolved.parent == self._run
            and resolved.name.casefold() in _RUNTIME_OWNED_FOLDED
        ):
            raise PathError(
                "out_of_scope",
                f"{relpath!r} is written by the run itself "
                f"({', '.join(sorted(RUNTIME_OWNED))} are not yours to edit). "
                "Report through finish_stage or fail_stage; anything else you "
                f"want to keep goes in {self._run_rel}/ under a different name.",
            )
        # Second gate, kept deliberately even though the containment check above
        # already refuses canvas.json and history/ today. It is the reason the
        # store-owned invariant does not depend on these roots staying narrow:
        # if a later change ever widens the write scope, this line still refuses
        # the files the project store owns.
        assert_writable(self.project_root, relpath)
        return resolved

    def resolve_script(self, relpath: str) -> Path:
        resolved = resolve_in_project(self.project_root, relpath)
        if any(_within(resolved, root) for root in (self._workspace, self._run)):
            return resolved
        if self._is_stage_script(resolved):
            return resolved
        raise self._refuse(relpath, "run", self._executable_roots())

    # -- roots --------------------------------------------------------

    def readable_roots(self) -> tuple[str, ...]:
        """Folders first (trailing slash), then the exact files this run was
        wired. Used verbatim in the tool guidance and in every read refusal, so
        the agent is told the same thing in both places.
        """
        return (
            f"{self._workspace_rel}/",
            f"{self._run_rel}/",
            f"{self._workflow_rel}/",
            *self._input_rels,
            *self._upstream_rels,
        )

    def _writable_roots(self) -> tuple[str, ...]:
        return (f"{self._workspace_rel}/", f"{self._run_rel}/")

    def _executable_roots(self) -> tuple[str, ...]:
        return (
            f"{self._workspace_rel}/",
            f"{self._run_rel}/",
            f"{self._workflow_rel}/<stage>/scripts/",
        )

    # -- helpers ------------------------------------------------------

    def _is_stage_script(self, resolved: Path) -> bool:
        if not _within(resolved, self._workflow):
            return False
        parts = resolved.relative_to(self._workflow).parts
        # workflow/<stage>/scripts/... — the stage folder, then a literal
        # scripts folder. rules.md sits beside it and is readable, not runnable.
        return len(parts) >= 3 and parts[1] == "scripts"

    def _refuse(self, relpath: str, verb: str, roots: tuple[str, ...]) -> PathError:
        return PathError(
            "out_of_scope",
            f"{relpath!r} is outside this agent's {verb} scope. "
            f"You may {verb}: {', '.join(roots)}",
        )
```

Two notes on decisions the tests above pin, so a reviewer does not have to
reverse-engineer them:

- **Traversal and absolute paths come back from the FIRST gate, not as
  `out_of_scope`.** The code says which gate did the work, and an agent that
  asked for `/etc/passwd` needs to be told it left the project, not handed a
  list of folders it may read instead.

  *Corrected during implementation (2026-09-03):* the two are not the same
  code. An absolute path is `path_outside_project`; a `..` traversal is
  `invalid_name`, because `normalize_relpath` runs `validate_segment` over
  every part before the containment check and `validate_segment` rejects
  `".."` by name. That is Phase 1's established contract —
  `tests/test_paths.py` deliberately asserts only `PathError` for traversal
  and reserves `path_outside_project` for absolute paths and symlink escapes.
  The tests in this task were written to the real behavior rather than
  `paths.py` being changed to match a new test: a Phase 1 error code is not
  worth breaking to make a Phase 2 assertion prettier, and the security
  property is untouched either way — traversal is still refused by the first
  gate and is still never relabelled `out_of_scope`.
- **`assert_writable` is belt-and-braces here, and knowingly so.** With the
  scope check running first, no ordinary path can reach it — `canvas.json` and
  `history/` are already outside the workspace and the run folder, and a symlink
  aimed at them resolves outside those roots too. It stays because it is the
  line that keeps the store-owned invariant true if the write roots are ever
  widened, and because a security assertion that costs one call is worth more
  than the tidiness of deleting it.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_agent_scope.py -v`
Expected: PASS, nothing skipped in the container. On a Windows host the four
symlink tests skip.

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: the whole suite green.

## Task 7: The six tools and the agent toolset

Delivers the dispatch half of TASK-019. The scope gate from Task 6 says what
is reachable; this task is what the model can actually ask for, and — more
important — the rule that **every mistake the model can make comes back as a
tool result, never as an exception**. An exception ends a run. A tool result
lets the agent fix its own error, which is the whole of SPEC §5.

**Read before starting:** SPEC §5's tool table, and deltas C, J and M.

**Files:**
- Create: `backend/wocai/runtime/tools.py`
- Modify: `backend/wocai/store/store.py` (add `list_dir`)
- Test: `backend/tests/test_agent_tools.py`

**Interfaces:**
- Consumes: `models.types.{ToolCall, ToolSpec}`, `runtime.scope.AgentScope`,
  `runtime.executor.ScriptExecutor`, `store.store.ProjectStore`,
  `store.commands.{Author, WriteFile}`, `store.runstate.RUNTIME_OWNED`
- Produces:
  - `ToolResult(content, is_error, terminal, outputs, report)`
  - `Toolset` Protocol: `specs() -> list[ToolSpec]`, `async dispatch(call) -> ToolResult`
  - `AgentToolset(store, scope, executor, project, agent, run_id, author)`
  - `TOOL_SPECS: list[ToolSpec]` — the six, as JSON Schema
  - `ProjectStore.list_dir(project_id, relpath) -> list[str]`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_agent_tools.py`:

```python
import json
from pathlib import Path

import pytest

from wocai.models.types import ToolCall
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import TOOL_SPECS, AgentToolset
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder
from wocai.store.store import ProjectStore

RUNNER = Author(kind="agent_run", id="r1")
USER = Author()
RUN = "agents/extractor/runs/r1"


@pytest.fixture
async def toolset(tmp_path: Path) -> AgentToolset:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    project_root = store.project_root("demo")
    (project_root / "files").mkdir(exist_ok=True)
    (project_root / "files" / "input.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    return AgentToolset(
        store=store,
        scope=AgentScope(
            project_root=project_root,
            agent="extractor",
            run_id="r1",
            inputs=("files/input.csv",),
            upstream=(),
        ),
        executor=ScriptExecutor(timeout_s=10, memory_cap_mb=1024, output_cap_bytes=8192),
        project="demo",
        agent="extractor",
        run_id="r1",
        author=RUNNER,
    )


def call(name: str, arguments: dict | str, call_id: str = "c1") -> ToolCall:
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return ToolCall(id=call_id, name=name, arguments=raw)


def test_the_toolset_offers_exactly_the_six_tools_the_spec_names():
    """SPEC §5 lists six. Adding a seventh needs a spec amendment, not a commit."""
    assert sorted(spec.name for spec in TOOL_SPECS) == [
        "fail_stage",
        "finish_stage",
        "list_files",
        "read_file",
        "run_script",
        "write_file",
    ]
    for spec in TOOL_SPECS:
        assert spec.parameters["type"] == "object"
        assert spec.description.strip()


async def test_reading_a_wired_input_returns_its_content(toolset):
    result = await toolset.dispatch(call("read_file", {"path": "files/input.csv"}))
    assert result.is_error is False
    assert "a,b" in result.content


async def test_writing_lands_in_the_run_folder_through_the_store(toolset):
    result = await toolset.dispatch(
        call("write_file", {"path": f"{RUN}/out.csv", "text": "x\n"})
    )
    assert result.is_error is False
    assert toolset._store.read_file("demo", f"{RUN}/out.csv").text == "x\n"


async def test_malformed_arguments_come_back_as_a_tool_error_not_an_exception(toolset):
    """The single most important behavior in this file. A model that emits bad
    JSON has made a recoverable mistake; raising here would end the run."""
    result = await toolset.dispatch(call("read_file", "{not json"))
    assert result.is_error is True
    assert result.terminal is None
    assert "json" in result.content.lower()


async def test_a_missing_required_argument_is_a_tool_error(toolset):
    result = await toolset.dispatch(call("read_file", {}))
    assert result.is_error is True
    assert "path" in result.content


async def test_an_unknown_tool_name_is_a_tool_error_that_lists_the_real_ones(toolset):
    result = await toolset.dispatch(call("delete_everything", {}))
    assert result.is_error is True
    assert "read_file" in result.content


async def test_an_out_of_scope_path_is_a_tool_error_naming_what_is_allowed(toolset):
    """The message is the agent's only way to self-correct, so it must say
    where it MAY go, not just that it may not go there."""
    result = await toolset.dispatch(call("read_file", {"path": "../../etc/passwd"}))
    assert result.is_error is True
    assert "workspace" in result.content


async def test_reading_a_file_that_is_not_there_is_a_tool_error(toolset):
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/absent.csv"}))
    assert result.is_error is True
    assert result.terminal is None


async def test_a_large_file_is_truncated_with_a_visible_marker(toolset):
    """Without a cap, one big input becomes a provider 400 the agent cannot
    recover from — the context window is a rail like any other."""
    await toolset.dispatch(
        call("write_file", {"path": f"{RUN}/big.txt", "text": "x" * 200_000})
    )
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/big.txt"}))
    assert result.is_error is False
    assert len(result.content) < 200_000
    assert "truncated" in result.content.lower()


async def test_a_binary_file_is_reported_not_mangled(toolset):
    project_root = toolset._store.project_root("demo")
    (project_root / "files" / "scan.pdf").write_bytes(b"%PDF-1.4\x00\xff\xfe binary")
    scoped = toolset.with_inputs(("files/input.csv", "files/scan.pdf"))
    result = await scoped.dispatch(call("read_file", {"path": "files/scan.pdf"}))
    assert result.is_error is False
    assert "binary" in result.content.lower()
    # Names the way out, since pypdf and Pillow are in the image (SPEC §9).
    assert "script" in result.content.lower()


async def test_listing_a_folder_shows_its_files(toolset):
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/a.txt", "text": "1"}))
    result = await toolset.dispatch(call("list_files", {"path": RUN}))
    assert "a.txt" in result.content


async def test_running_a_script_returns_its_output(toolset):
    await toolset.dispatch(
        call("write_file", {"path": f"{RUN}/ok.py", "text": "print('hello from the script')"})
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/ok.py"}))
    assert result.is_error is False
    assert "hello from the script" in result.content
    assert "exit code 0" in result.content


async def test_a_crashing_script_is_a_tool_result_carrying_the_traceback(toolset):
    """SPEC §5, stated as a test: the traceback flows back into the loop and
    the agent is free to fix it. `is_error` is True so the model sees it went
    wrong; `terminal` is None so the run continues."""
    await toolset.dispatch(
        call(
            "write_file",
            {"path": f"{RUN}/boom.py", "text": "raise ValueError('deliberate crash')"},
        )
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/boom.py"}))
    assert result.is_error is True
    assert result.terminal is None
    assert "ValueError" in result.content
    assert "deliberate crash" in result.content


async def test_a_script_outside_the_executable_scope_is_refused(toolset):
    """`files/` is readable but not executable — delta in Task 6's scope."""
    project_root = toolset._store.project_root("demo")
    (project_root / "files" / "evil.py").write_text("print('no')", encoding="utf-8")
    scoped = toolset.with_inputs(("files/input.csv", "files/evil.py"))
    result = await scoped.dispatch(call("run_script", {"path": "files/evil.py"}))
    assert result.is_error is True


async def test_the_agent_cannot_overwrite_the_runtimes_own_files(toolset):
    """Delta C: the report is the trail, so a run may not edit it directly."""
    for name in ("run.json", "run-report.md", "run.log"):
        result = await toolset.dispatch(
            call("write_file", {"path": f"{RUN}/{name}", "text": "rewritten"})
        )
        assert result.is_error is True, name
        assert "finish_stage" in result.content


async def test_finish_stage_declares_outputs_and_ends_the_stage(toolset):
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/report.md", "text": "# done"}))
    result = await toolset.dispatch(
        call("finish_stage", {"outputs": [f"{RUN}/report.md"], "report": "Extracted 5 rows."})
    )
    assert result.terminal == "finish"
    assert result.outputs == [f"{RUN}/report.md"]
    assert result.report == "Extracted 5 rows."


async def test_finish_stage_refuses_an_output_that_does_not_exist(toolset):
    """"If a file exists, the work it represents is done" cuts both ways: a
    declared output that is not on disk means the stage is not done, and the
    agent gets told so rather than the run recording a file that is not there."""
    result = await toolset.dispatch(
        call("finish_stage", {"outputs": [f"{RUN}/ghost.csv"], "report": "all good"})
    )
    assert result.is_error is True
    assert result.terminal is None
    assert "ghost.csv" in result.content


async def test_finish_stage_refuses_an_output_outside_the_run_folder(toolset):
    await toolset.dispatch(
        call("write_file", {"path": "agents/extractor/workspace/scratch.csv", "text": "x"})
    )
    result = await toolset.dispatch(
        call(
            "finish_stage",
            {"outputs": ["agents/extractor/workspace/scratch.csv"], "report": "done"},
        )
    )
    assert result.is_error is True
    assert "run folder" in result.content


async def test_finish_stage_with_no_outputs_is_allowed(toolset):
    """A stage that only reasons — reading, deciding, writing its report — is
    a legitimate stage; requiring a file would push agents to invent one."""
    result = await toolset.dispatch(call("finish_stage", {"outputs": [], "report": "Nothing to do."}))
    assert result.terminal == "finish"


async def test_fail_stage_carries_what_was_tried_and_what_is_needed(toolset):
    result = await toolset.dispatch(
        call("fail_stage", {"tried": "parsed the PDF three ways", "needed": "a text-layer PDF"})
    )
    assert result.terminal == "fail"
    assert "tried" in result.content.lower()
    assert "text-layer PDF" in result.content
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_agent_tools.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.runtime.tools'`

- [ ] **Step 3: Add `list_dir` to the store**

```python
    def list_dir(self, project_id: str, relpath: str) -> list[str]:
        """Project-relative paths of a folder's direct children, folders marked
        with a trailing slash. Not recursive: a listing the agent asked for
        should be one it can read, and a workspace after ten iterations is not."""
        root = self.project_root(project_id)
        target = resolve_in_project(root, relpath)
        if not target.is_dir():
            raise PathError("not_found", f"{relpath!r} is not a folder in this project")
        return sorted(
            f"{relpath}/{entry.name}" + ("/" if entry.is_dir() else "")
            for entry in target.iterdir()
        )
```

- [ ] **Step 4: Write `runtime/tools.py`**

```python
from __future__ import annotations

import json
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from wocai.models.types import ToolCall, ToolSpec
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.scope import AgentScope
from wocai.store.commands import Author, WriteFile
from wocai.store.paths import PathError
from wocai.store.runstate import run_dir
from wocai.store.store import ProjectStore

# A read that fills the context window becomes a provider 400 the agent cannot
# recover from, so the context window is a rail like the token budget is.
READ_CAP_CHARS = 60_000
SCRIPT_OUTPUT_IN_RESULT = 8_000


class ToolResult(BaseModel):
    content: str
    """What the model sees. Errors are phrased as instructions, not verdicts."""
    is_error: bool = False
    terminal: Literal["finish", "fail"] | None = None
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None


class Toolset(Protocol):
    """The seam that lets agents and the Assistant share one engine (SPEC §6).

    `run_loop` knows this Protocol and nothing else about what a tool does, so
    Phase 3 supplies a different implementation — canvas tools, project-wide
    authoring, run control — and the loop is untouched.
    """

    def specs(self) -> list[ToolSpec]: ...

    async def dispatch(self, call: ToolCall) -> ToolResult: ...


TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="read_file",
        description=(
            "Read a text file. Paths are project-relative. You can read your "
            "workspace, this run's folder, the files wired into this run, the "
            "outputs of upstream runs, and your own workflow's rules. Large "
            "files come back truncated; binary files do not come back at all — "
            "process those with a script."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="write_file",
        description=(
            "Write a text file, creating or replacing it. You can write inside "
            "your workspace and inside this run's folder, nowhere else. Report "
            "what a stage did through finish_stage, not by writing the run report."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
            "required": ["path", "text"],
        },
    ),
    ToolSpec(
        name="list_files",
        description="List a folder's direct contents. Same reach as read_file.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="run_script",
        description=(
            "Run a Python script and get its exit code, stdout and stderr back. "
            "The script runs with its working directory set to this run's folder, "
            "so inside the script the run folder is '.' — a file you wrote at "
            "'agents/<you>/runs/<run>/data.csv' is just 'data.csv' there. pandas, "
            "openpyxl, Pillow and pypdf are installed. If it crashes you get the "
            "traceback: read it, fix the script, run it again. You can run scripts "
            "in your workspace, in this run's folder, and the ones attached to "
            "your stages — the attached ones are read-only, so copy one into your "
            "workspace to change it."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "args": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="finish_stage",
        description=(
            "Declare this stage done. 'outputs' names the files this stage "
            "produced, project-relative, inside this run's folder — they must "
            "already exist. 'report' is your account of what you did and why; it "
            "becomes this stage's section of the run report, so write what "
            "actually happened, including anything that went wrong on the way."
        ),
        parameters={
            "type": "object",
            "properties": {
                "outputs": {"type": "array", "items": {"type": "string"}},
                "report": {"type": "string"},
            },
            "required": ["outputs", "report"],
        },
    ),
    ToolSpec(
        name="fail_stage",
        description=(
            "Give up on this stage. Only after you have genuinely tried to "
            "recover. 'tried' is what you attempted; 'needed' is what would let "
            "this stage succeed. Both go on the record and are what a human "
            "reads first."
        ),
        parameters={
            "type": "object",
            "properties": {"tried": {"type": "string"}, "needed": {"type": "string"}},
            "required": ["tried", "needed"],
        },
    ),
]

_NAMES = ", ".join(sorted(spec.name for spec in TOOL_SPECS))


class AgentToolset:
    """SPEC §5's six tools, bound to one agent, one run and one scope.

    Every failure mode below returns a ToolResult with `is_error=True`. None of
    them raises. That is not defensive style — it is the mechanism SPEC §5's
    self-recovery is made of: an exception here ends a run, while a result
    gives the agent the error text and another iteration to act on it. The only
    things that escape this class are genuine infrastructure failures, which
    the loop is meant to end a run on.
    """

    def __init__(
        self,
        *,
        store: ProjectStore,
        scope: AgentScope,
        executor: ScriptExecutor,
        project: str,
        agent: str,
        run_id: str,
        author: Author,
    ) -> None:
        self._store = store
        self._scope = scope
        self._executor = executor
        self._project = project
        self._agent = agent
        self._run_id = run_id
        self._author = author
        self._run_prefix = run_dir(agent, run_id)

    def with_inputs(self, inputs: tuple[str, ...]) -> "AgentToolset":
        """A copy whose scope admits a different set of wired inputs. Used by
        tests and by resume, which re-resolves wiring (delta E)."""
        return AgentToolset(
            store=self._store,
            scope=self._scope.with_inputs(inputs),
            executor=self._executor,
            project=self._project,
            agent=self._agent,
            run_id=self._run_id,
            author=self._author,
        )

    def specs(self) -> list[ToolSpec]:
        return TOOL_SPECS

    async def dispatch(self, call: ToolCall) -> ToolResult:
        handler = getattr(self, f"_tool_{call.name}", None)
        if handler is None:
            return _error(f"There is no tool called {call.name!r}. The tools are: {_NAMES}.")
        try:
            arguments = json.loads(call.arguments or "{}")
        except json.JSONDecodeError as exc:
            return _error(
                f"The arguments for {call.name} were not valid JSON ({exc.msg}). "
                f"Send them again as a JSON object."
            )
        if not isinstance(arguments, dict):
            return _error(f"The arguments for {call.name} must be a JSON object.")
        try:
            return await handler(arguments)
        except PathError as exc:
            # Scope and path refusals. The message names the allowed roots, so
            # the agent can correct itself on the next iteration.
            return _error(exc.message)

    # -- the six ------------------------------------------------------

    async def _tool_read_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "read_file")
        self._scope.resolve_read(path)
        content = self._store.read_file(self._project, path)
        if content.binary or content.text is None:
            return ToolResult(
                content=(
                    f"{path} is a binary file, so it cannot be read as text. "
                    "Process it with a script instead — pypdf, Pillow, pandas and "
                    "openpyxl are installed."
                )
            )
        if len(content.text) > READ_CAP_CHARS:
            return ToolResult(
                content=(
                    content.text[:READ_CAP_CHARS]
                    + f"\n\n[truncated: {path} is {len(content.text)} characters, "
                    f"showing the first {READ_CAP_CHARS}. Use a script to process "
                    "the whole file.]"
                )
            )
        return ToolResult(content=content.text)

    async def _tool_write_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "write_file")
        text = _require(arguments, "text", "write_file")
        # The runtime-owned carve-out (delta C) is enforced inside
        # `resolve_write`, not here. One rule, one place: two spellings of
        # "the run owns this file" drift, and the drift is silent until an
        # agent overwrites its own run report.
        self._scope.resolve_write(path)
        await self._store.apply(
            WriteFile(project=self._project, path=path, text=text), self._author
        )
        return ToolResult(content=f"Wrote {len(text)} characters to {path}.")

    async def _tool_list_files(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "list_files")
        self._scope.resolve_read(path)
        entries = self._store.list_dir(self._project, path)
        if not entries:
            return ToolResult(content=f"{path} is empty.")
        return ToolResult(content="\n".join(entries))

    async def _tool_run_script(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "run_script")
        args = arguments.get("args") or []
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return _error("run_script's 'args' must be a list of strings.")
        script = self._scope.resolve_script(path)
        cwd = self._scope.resolve_read(self._run_prefix)
        result = await self._executor.run(script=script, cwd=cwd, args=args)

        if result.timed_out:
            return _error(
                f"{path} was killed after the time limit. Make it finish faster, or "
                f"do the work in smaller pieces.\n"
                f"{_streams(result)}"
            )
        summary = f"{path} finished with exit code {result.exit_code}.\n{_streams(result)}"
        # A non-zero exit is a TOOL RESULT, not a run failure (SPEC §5). The
        # traceback is in stderr and the agent gets another iteration.
        return ToolResult(content=summary, is_error=result.exit_code != 0)

    async def _tool_finish_stage(self, arguments: dict) -> ToolResult:
        outputs = arguments.get("outputs")
        report = arguments.get("report")
        if not isinstance(outputs, list) or not all(isinstance(o, str) for o in outputs):
            return _error("finish_stage's 'outputs' must be a list of file paths.")
        if not isinstance(report, str) or not report.strip():
            return _error(
                "finish_stage needs a 'report': what you did and why. It becomes "
                "this stage's section of the run report."
            )
        prefix = f"{self._run_prefix}/"
        for path in outputs:
            if not path.startswith(prefix):
                return _error(
                    f"{path} is not in this run's folder. A stage's outputs live in "
                    f"{self._run_prefix}/ — copy the file there and declare it again."
                )
            self._scope.resolve_read(path)
            content_exists = self._store.file_exists(self._project, path)
            if not content_exists:
                return _error(
                    f"You declared {path} as an output, but it is not on disk. "
                    "Write it first, then finish the stage."
                )
        return ToolResult(
            content="Stage finished.", terminal="finish", outputs=outputs, report=report
        )

    async def _tool_fail_stage(self, arguments: dict) -> ToolResult:
        tried = _require(arguments, "tried", "fail_stage")
        needed = _require(arguments, "needed", "fail_stage")
        return ToolResult(
            content=f"Stage failed.\nTried: {tried}\nNeeded: {needed}",
            terminal="fail",
            report=f"Tried: {tried}\nNeeded: {needed}",
        )


class _MissingArgument(PathError):
    pass


def _require(arguments: dict, field: str, tool: str) -> str:
    value = arguments.get(field)
    if not isinstance(value, str):
        raise _MissingArgument(
            "invalid_name", f"{tool} needs a '{field}' argument (a string)."
        )
    return value


def _error(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


def _streams(result) -> str:
    parts = []
    if result.stdout:
        parts.append(f"stdout:\n{result.stdout[:SCRIPT_OUTPUT_IN_RESULT]}")
    if result.stderr:
        parts.append(f"stderr:\n{result.stderr[:SCRIPT_OUTPUT_IN_RESULT]}")
    return "\n".join(parts) if parts else "(no output)"
```

Add the small `file_exists` read model to `ProjectStore` alongside `list_dir`:

```python
    def file_exists(self, project_id: str, relpath: str) -> bool:
        root = self.project_root(project_id)
        return resolve_in_project(root, relpath).is_file()
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_agent_tools.py -v`
Expected: PASS.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---

## Task 8: The loop engine, the budget rails, and the fake-LLM harness

Delivers TASK-008, TASK-018's engine half and TASK-020. This is the shared
engine: Phase 3's Assistant runs the same function with a different toolset.
It must therefore know nothing about runs, stores, reports or the canvas — it
takes an adapter, a conversation, a toolset and a budget, and emits events.

**Read before starting:** SPEC §5's loop and failure rules, §11's budget rails,
§13's testing strategy, and deltas I and J.

**Files:**
- Create: `backend/wocai/runtime/loop.py`, `backend/tests/fake_llm.py`
- Test: `backend/tests/test_agent_loop.py`

**Interfaces:**
- Consumes: `models.types.{ChatResponse, Message, ModelAdapter, ModelError, Usage}`,
  `runtime.tools.{Toolset, ToolResult}`
- Produces:
  - `Budget(max_iterations, stage_token_budget)`
  - `LoopEvent(kind, iteration, detail, usage)`
  - `LoopOutcome(status, outputs, report, usage, usage_known, iterations, reason)`
  - `async run_loop(adapter, messages, toolset, budget, observer=None) -> LoopOutcome`
  - `tests/fake_llm.ScriptedModel` and its reply builders `say`, `tool`, `batch`,
    `finish`, `fail`, `boom`

- [ ] **Step 1: Write the fake LLM**

`backend/tests/fake_llm.py` — the harness TASK-008 asks for. Scripted
tool-call replies driving the real loop deterministically, with no tokens
spent and no network involved.

```python
"""A scripted stand-in for a model, implementing `ModelAdapter`.

TASK-008. It plays a fixed list of replies in order, records every
conversation it was handed, and can raise a ModelError on cue. Because it
satisfies the same Protocol the real adapter does, the loop, the toolset, the
executor, the store and the run manager under test are all the real ones —
the model is the only thing replaced, which is exactly the seam SPEC §13
asks for.

Never shipped in `wocai/`.
"""

from __future__ import annotations

import json
from typing import Callable

from wocai.models.types import ChatResponse, Message, ModelError, ToolCall, ToolSpec, Usage

Reply = ChatResponse | ModelError | Callable[[list[Message]], "Reply"]

_next_id = iter(f"call_{n}" for n in range(1, 10_000))


def say(text: str, *, prompt: int = 10, completion: int = 5) -> ChatResponse:
    """A reply with words and no action — the loop should nudge and continue."""
    return ChatResponse(
        message=Message(role="assistant", content=text),
        usage=Usage(prompt_tokens=prompt, completion_tokens=completion),
    )


def tool(name: str, *, prompt: int = 10, completion: int = 5, **arguments) -> ChatResponse:
    return batch((name, arguments), prompt=prompt, completion=completion)


def batch(*calls: tuple[str, dict], prompt: int = 10, completion: int = 5) -> ChatResponse:
    """Several tool calls in one reply — the parallel-call case (delta J)."""
    return ChatResponse(
        message=Message(
            role="assistant",
            tool_calls=[
                ToolCall(id=next(_next_id), name=name, arguments=json.dumps(arguments))
                for name, arguments in calls
            ],
        ),
        usage=Usage(prompt_tokens=prompt, completion_tokens=completion),
    )


def finish(outputs: list[str], report: str) -> ChatResponse:
    return tool("finish_stage", outputs=outputs, report=report)


def fail(tried: str, needed: str) -> ChatResponse:
    return tool("fail_stage", tried=tried, needed=needed)


def boom(kind: str = "unreachable", message: str = "provider is down") -> ModelError:
    return ModelError(kind, message)  # type: ignore[arg-type]


def unmetered(text: str) -> ChatResponse:
    """A provider that answers without reporting usage (delta I)."""
    return ChatResponse(
        message=Message(role="assistant", content=text), usage=Usage(), usage_reported=False
    )


class ScriptedModel:
    """Plays `script` in order. Running past the end is a test bug, not a
    model behavior, so it raises loudly rather than looping forever."""

    label = "fake"

    def __init__(self, script: list[Reply]) -> None:
        self._script = list(script)
        self.calls: list[list[Message]] = []
        self.tools_offered: list[list[ToolSpec]] = []

    async def complete(self, messages: list[Message], tools: list[ToolSpec]) -> ChatResponse:
        self.calls.append([m.model_copy(deep=True) for m in messages])
        self.tools_offered.append(list(tools))
        if not self._script:
            raise AssertionError(
                f"ScriptedModel ran out of replies after {len(self.calls)} calls — "
                "the loop asked for more turns than the test scripted"
            )
        reply = self._script.pop(0)
        if callable(reply):
            reply = reply(messages)
        if isinstance(reply, ModelError):
            raise reply
        return reply

    def saw_tool_result_containing(self, needle: str) -> bool:
        """Did the model actually receive this text back as a tool result?

        The self-recovery test asserts on this: "the agent fixed the script"
        is only meaningful if the traceback genuinely reached the model.
        """
        return any(
            message.role == "tool" and needle in (message.content or "")
            for conversation in self.calls
            for message in conversation
        )
```

- [ ] **Step 2: Write the failing loop tests**

`backend/tests/test_agent_loop.py`:

```python
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, batch, boom, fail, finish, say, tool, unmetered
from wocai.models.types import Message, ModelError, ToolSpec
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.loop import Budget, run_loop
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import AgentToolset, ToolResult
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder
from wocai.store.store import ProjectStore

RUN = "agents/extractor/runs/r1"
START = [Message(role="user", content="Run stage 10.")]


class RecordingToolset:
    """A toolset that records calls and returns canned results, so the loop's
    own behavior is tested without dragging in disk or subprocesses."""

    def __init__(self, results: dict[str, ToolResult]) -> None:
        self.results = results
        self.dispatched: list[str] = []

    def specs(self) -> list[ToolSpec]:
        return [ToolSpec(name=name, description=name, parameters={"type": "object"}) for name in self.results]

    async def dispatch(self, call):
        self.dispatched.append(call.name)
        return self.results[call.name]


def plain_budget(**overrides) -> Budget:
    fields = {"max_iterations": 10, "stage_token_budget": 100_000}
    fields.update(overrides)
    return Budget(**fields)


async def test_the_loop_ends_when_the_model_finishes_the_stage():
    model = ScriptedModel([finish([f"{RUN}/out.csv"], "Wrote 5 rows.")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="Stage finished.", terminal="finish",
                                    outputs=[f"{RUN}/out.csv"], report="Wrote 5 rows.")}
    )
    outcome = await run_loop(adapter=model, messages=list(START), toolset=tools, budget=plain_budget())
    assert outcome.status == "finished"
    assert outcome.outputs == [f"{RUN}/out.csv"]
    assert outcome.report == "Wrote 5 rows."
    assert outcome.iterations == 1


async def test_the_loop_ends_when_the_model_fails_the_stage():
    model = ScriptedModel([fail("three parsers", "a text-layer PDF")])
    tools = RecordingToolset(
        {"fail_stage": ToolResult(content="Stage failed.", terminal="fail",
                                  report="Tried: three parsers\nNeeded: a text-layer PDF")}
    )
    outcome = await run_loop(adapter=model, messages=list(START), toolset=tools, budget=plain_budget())
    assert outcome.status == "failed"
    assert "text-layer PDF" in outcome.reason


async def test_a_reply_with_no_tool_call_is_nudged_rather_than_ending_the_stage():
    """A model that narrates instead of acting is common and recoverable. The
    nudge is what turns it back into a tool call instead of ending the run."""
    model = ScriptedModel([say("Let me think about this."), finish([], "Done.")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="Done.")}
    )
    outcome = await run_loop(adapter=model, messages=list(START), toolset=tools, budget=plain_budget())
    assert outcome.status == "finished"
    assert outcome.iterations == 2
    nudged = model.calls[1]
    assert nudged[-1].role == "user"
    assert "tool" in (nudged[-1].content or "").lower()


async def test_the_iteration_limit_stops_a_runaway_loop():
    model = ScriptedModel([say("thinking")] * 3)
    outcome = await run_loop(
        adapter=model, messages=list(START), toolset=RecordingToolset({}),
        budget=plain_budget(max_iterations=3),
    )
    assert outcome.status == "iterations_exhausted"
    assert outcome.iterations == 3
    assert "3" in outcome.reason


async def test_the_token_budget_stops_the_loop_before_the_next_call():
    """Checked BEFORE calling, so a breach costs nothing extra — the point of a
    budget is not to notice overspending after paying for it."""
    model = ScriptedModel([say("a", prompt=60, completion=40), say("b")])
    outcome = await run_loop(
        adapter=model, messages=list(START), toolset=RecordingToolset({}),
        budget=plain_budget(stage_token_budget=100),
    )
    assert outcome.status == "budget_exhausted"
    assert len(model.calls) == 1
    assert outcome.usage.total == 100
    assert "100" in outcome.reason


async def test_usage_is_summed_across_every_call():
    model = ScriptedModel([say("a", prompt=10, completion=5), finish([], "done")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="done")}
    )
    outcome = await run_loop(adapter=model, messages=list(START), toolset=tools, budget=plain_budget())
    assert outcome.usage.prompt_tokens == 20
    assert outcome.usage.completion_tokens == 10
    assert outcome.usage_known is True


async def test_an_unmetered_provider_says_so_and_falls_back_to_the_iteration_rail():
    """Delta I. Reporting 0 tokens for a provider that never told us would be
    the spend counter lying, which is the same defect class as a lying canvas."""
    model = ScriptedModel([unmetered("thinking")] * 2)
    outcome = await run_loop(
        adapter=model, messages=list(START), toolset=RecordingToolset({}),
        budget=plain_budget(max_iterations=2, stage_token_budget=1),
    )
    assert outcome.usage_known is False
    assert outcome.status == "iterations_exhausted"  # not budget_exhausted
    assert outcome.usage.total == 0


async def test_several_tool_calls_in_one_reply_run_in_order():
    model = ScriptedModel([batch(("read_file", {"path": "a"}), ("read_file", {"path": "b"})), finish([], "d")])
    tools = RecordingToolset(
        {
            "read_file": ToolResult(content="content"),
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="d"),
        }
    )
    await run_loop(adapter=model, messages=list(START), toolset=tools, budget=plain_budget())
    assert tools.dispatched == ["read_file", "read_file", "finish_stage"]


async def test_a_terminal_tool_ends_the_batch_and_later_calls_are_not_run():
    """Delta J. Any other rule lets a stage finish and then keep writing."""
    model = ScriptedModel([batch(("finish_stage", {}), ("write_file", {"path": "x", "text": "y"}))])
    tools = RecordingToolset(
        {
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="d"),
            "write_file": ToolResult(content="written"),
        }
    )
    outcome = await run_loop(adapter=model, messages=list(START), toolset=tools, budget=plain_budget())
    assert tools.dispatched == ["finish_stage"]
    assert outcome.status == "finished"


async def test_a_model_error_is_not_swallowed():
    """Infrastructure breakage is one of SPEC §5's three run-ending causes, and
    the loop is not the place that decides what to do about it."""
    model = ScriptedModel([boom("unreachable", "provider is down")])
    with pytest.raises(ModelError) as exc:
        await run_loop(
            adapter=model, messages=list(START), toolset=RecordingToolset({}), budget=plain_budget()
        )
    assert exc.value.kind == "unreachable"


async def test_the_observer_sees_the_loop_as_it_happens():
    seen: list[tuple[str, int]] = []

    async def observer(event) -> None:
        seen.append((event.kind, event.iteration))

    model = ScriptedModel([tool("read_file", path="a"), finish([], "done")])
    tools = RecordingToolset(
        {
            "read_file": ToolResult(content="content"),
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="done"),
        }
    )
    await run_loop(
        adapter=model, messages=list(START), toolset=tools, budget=plain_budget(), observer=observer
    )
    kinds = [kind for kind, _ in seen]
    assert kinds[0] == "iteration"
    assert "tool_call" in kinds and "tool_result" in kinds
    assert kinds[-1] == "end"


async def test_the_agent_recovers_from_a_crashing_script_without_the_run_failing(tmp_path: Path):
    """TASK-008's headline case, against the REAL toolset, executor and store.

    The model writes a broken script, runs it, gets a traceback back as a tool
    result, writes a fixed one, runs that, and finishes. Nothing about this is
    mocked except the model itself.
    """
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    author = Author(kind="agent_run", id="r1")
    await store.apply(CreateProject(name="demo"), Author())
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), Author())
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), author)

    toolset = AgentToolset(
        store=store,
        scope=AgentScope(project_root=store.project_root("demo"), agent="extractor", run_id="r1",
                         inputs=(), upstream=()),
        executor=ScriptExecutor(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=16_384),
        project="demo", agent="extractor", run_id="r1", author=author,
    )
    model = ScriptedModel([
        tool("write_file", path=f"{RUN}/build.py",
             text="rows = [1, 2, 3]\nopen('out.csv', 'w').write(rows)\n"),
        tool("run_script", path=f"{RUN}/build.py"),
        tool("write_file", path=f"{RUN}/build.py",
             text="rows = [1, 2, 3]\nopen('out.csv', 'w').write('\\n'.join(str(r) for r in rows))\n"),
        tool("run_script", path=f"{RUN}/build.py"),
        finish([f"{RUN}/out.csv"], "First attempt passed a list to write(); fixed it and reran."),
    ])

    outcome = await run_loop(
        adapter=model, messages=list(START), toolset=toolset, budget=plain_budget()
    )

    assert outcome.status == "finished"
    assert outcome.outputs == [f"{RUN}/out.csv"]
    # The crash genuinely reached the model — otherwise "it recovered" is a
    # claim about a script that happened to be replaced, not about recovery.
    assert model.saw_tool_result_containing("TypeError")
    # And every file produced along the way is still there, failed attempt
    # included: that trail is the point (SPEC §5).
    assert store.read_file("demo", f"{RUN}/out.csv").text == "1\n2\n3"
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_agent_loop.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.runtime.loop'`

- [ ] **Step 4: Write `runtime/loop.py`**

```python
from __future__ import annotations

from typing import Awaitable, Callable, Literal

from pydantic import BaseModel, Field

from wocai.models.types import Message, ModelAdapter, Usage
from wocai.runtime.tools import Toolset

LoopStatus = Literal["finished", "failed", "budget_exhausted", "iterations_exhausted"]

NUDGE = (
    "You answered with words but called no tool. Nothing happens in this stage "
    "except through tools. Call the tool you need, or finish_stage if the work "
    "is done, or fail_stage if you genuinely cannot continue."
)


class Budget(BaseModel):
    """SPEC §11's two rails. App defaults, overridable per agent."""

    max_iterations: int
    stage_token_budget: int


class LoopEvent(BaseModel):
    kind: Literal["iteration", "tool_call", "tool_result", "nudge", "end"]
    iteration: int
    detail: str
    usage: Usage | None = None


Observer = Callable[[LoopEvent], Awaitable[None]]


class LoopOutcome(BaseModel):
    status: LoopStatus
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    iterations: int = 0
    reason: str | None = None


async def run_loop(
    *,
    adapter: ModelAdapter,
    messages: list[Message],
    toolset: Toolset,
    budget: Budget,
    observer: Observer | None = None,
) -> LoopOutcome:
    """The shared engine (SPEC §5, §6). One model call is one iteration.

    Knows nothing about runs, stores, reports or the canvas — it takes a
    conversation and a toolset and returns what happened. That is what lets
    Phase 3's Assistant run this same function with a completely different
    toolset, rather than forking a second engine that drifts.

    `messages` is mutated in place: the caller owns the conversation and may
    want it after a failure. A ModelError propagates untouched — infrastructure
    breakage is a run-level decision (SPEC §5), not this function's.
    """
    usage = Usage()
    usage_known = True
    iterations = 0

    async def emit(kind: str, detail: str, spend: Usage | None = None) -> None:
        if observer is not None:
            await observer(LoopEvent(kind=kind, iteration=iterations, detail=detail, usage=spend))

    while True:
        if iterations >= budget.max_iterations:
            reason = (
                f"Stopped after {iterations} iterations, the limit for this stage. "
                "The stage was not finished."
            )
            await emit("end", reason)
            return LoopOutcome(
                status="iterations_exhausted", usage=usage, usage_known=usage_known,
                iterations=iterations, reason=reason,
            )

        # Checked BEFORE the call: a budget that only notices a breach after
        # paying for it is a report, not a rail. Skipped entirely when the
        # provider reports no usage — enforcing a token limit on numbers we do
        # not have would stop runs at an arbitrary point (delta I).
        if usage_known and usage.total >= budget.stage_token_budget:
            reason = (
                f"Stopped after spending {usage.total} tokens, reaching the "
                f"{budget.stage_token_budget}-token budget for this stage."
            )
            await emit("end", reason)
            return LoopOutcome(
                status="budget_exhausted", usage=usage, usage_known=usage_known,
                iterations=iterations, reason=reason,
            )

        iterations += 1
        await emit("iteration", f"calling {adapter.label}")
        response = await adapter.complete(messages, toolset.specs())
        usage = usage + response.usage
        usage_known = usage_known and response.usage_reported
        messages.append(response.message)
        await emit("iteration", f"{adapter.label} replied", response.usage)

        if not response.message.tool_calls:
            await emit("nudge", "reply carried no tool call")
            messages.append(Message(role="user", content=NUDGE))
            continue

        for call in response.message.tool_calls:
            await emit("tool_call", f"{call.name} {call.arguments[:200]}")
            result = await toolset.dispatch(call)
            messages.append(
                Message(role="tool", tool_call_id=call.id, content=result.content)
            )
            await emit(
                "tool_result",
                f"{call.name}: {'error' if result.is_error else 'ok'} — {result.content[:200]}",
            )

            if result.terminal is not None:
                # Delta J: a terminal tool ends the batch. Dispatching the rest
                # would let a finished stage keep writing files.
                skipped = [
                    other.name
                    for other in response.message.tool_calls[
                        response.message.tool_calls.index(call) + 1 :
                    ]
                ]
                if skipped:
                    await emit("tool_result", f"not run after {call.name}: {', '.join(skipped)}")
                status: LoopStatus = "finished" if result.terminal == "finish" else "failed"
                await emit("end", f"stage {status}")
                return LoopOutcome(
                    status=status,
                    outputs=result.outputs,
                    report=result.report,
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                    reason=None if status == "finished" else (result.report or result.content),
                )
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_agent_loop.py -v`
Expected: PASS, including the self-recovery test.

If the self-recovery test fails on the *first* script raising something other
than `TypeError`, read the traceback rather than adjusting the assertion:
`open(...).write([1,2,3])` raises `TypeError: write() argument must be str`.
The assertion is on the real behavior of the real interpreter in the image.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---

## Task 9: Stage context and the run report — the two pure text layers

Delivers TASK-018's context half and TASK-022's formatting half. Both are pure
functions over data: no disk, no clock, no store. That is deliberate — they are
the parts a human will read, so they must be testable by looking at the string
they produce.

The house style is inherited from Req_Extractor (`archive/extractor/`): a
`## Stage <nn> — <date>` section per stage, an honest account of what was
actually done, and "stop and name what must run first" when a prerequisite is
missing. Read `archive/extractor/pipeline.md` and one run report under
`archive/extractor/runs/*/run-report.md` before writing the formatter, and
imitate the register.

**Files:**
- Create: `backend/wocai/runtime/context.py`, `backend/wocai/runtime/report.py`
- Test: `backend/tests/test_stage_context.py`, `backend/tests/test_run_report.py`

**Interfaces:**
- Consumes: `models.types.Message`, `models.types.Usage`, `store.runstate.StageState`
- Produces:
  - `context.Manifest(inputs, upstream, prior_outputs, run_files, workspace_files, stage_scripts)`
  - `context.build_stage_context(...) -> list[Message]`
  - `report.stage_section(...) -> str`
  - `report.log_line(when, kind, detail) -> str`
  - `report.report_header(run_id, agent, model, created_at) -> str`

- [ ] **Step 1: Write the failing context tests**

`backend/tests/test_stage_context.py`:

```python
from wocai.runtime.context import Manifest, build_stage_context

SOUL = "# extractor\n\nYou pull requirements out of regulations."
RULES = "# Stage 10 — extract\n\n## Goal\n\nProduce 10-items.csv."

MANIFEST = Manifest(
    inputs=("files/spec.pdf",),
    upstream=("agents/scanner/runs/20260902-090000/pages.csv",),
    prior_outputs=("agents/extractor/runs/r1/00-notes.md",),
    run_files=("agents/extractor/runs/r1/00-notes.md",),
    workspace_files=("agents/extractor/workspace/helpers.py",),
    stage_scripts=("agents/extractor/workflow/10-extract/scripts/parse.py",),
)


def context(**overrides):
    fields = dict(
        soul=SOUL,
        rules=RULES,
        agent="extractor",
        stage_folder="10-extract",
        position=(1, 3),
        run_folder="agents/extractor/runs/r1",
        manifest=MANIFEST,
        attempt=1,
        previous_reason=None,
    )
    fields.update(overrides)
    return build_stage_context(**fields)


def test_the_context_is_a_system_message_and_an_opening_instruction():
    messages = context()
    assert [m.role for m in messages] == ["system", "user"]


def test_the_soul_and_the_stage_rules_are_both_present_verbatim():
    """SPEC §5: the loop is given soul.md and the stage's rules.md. Verbatim,
    because a human edited that markdown expecting it to be what the agent reads."""
    system = context()[0].content
    assert SOUL in system
    assert RULES in system


def test_files_appear_as_paths():
    system = context()[0].content
    assert "files/spec.pdf" in system
    assert "agents/scanner/runs/20260902-090000/pages.csv" in system
    assert "agents/extractor/workflow/10-extract/scripts/parse.py" in system


def test_the_builder_cannot_inline_file_content_because_it_never_receives_any():
    """SPEC §5 is explicit: "paths, not inlined content". Asserting on the
    signature rather than on the output is what makes this hold for every
    input, not just this fixture — a builder that has no file-content
    parameter cannot inline one. `soul` and `rules` are the deliberate
    exceptions: they ARE the instructions, not data to be processed."""
    import inspect

    parameters = set(inspect.signature(build_stage_context).parameters)
    assert parameters == {
        "soul", "rules", "agent", "stage_folder", "position",
        "run_folder", "manifest", "attempt", "previous_reason",
    }


def test_the_context_says_where_the_agent_is_in_the_workflow():
    system = context(position=(2, 3))[0].content
    assert "stage 2 of 3" in system.lower()


def test_an_empty_manifest_section_says_so_rather_than_being_omitted():
    """An absent heading reads as "I was not told"; "none" reads as "there are
    none". The difference decides whether an agent goes looking."""
    system = context(manifest=Manifest())[0].content
    assert "none" in system.lower()


def test_the_context_explains_that_a_scripts_working_directory_is_the_run_folder():
    """Delta M's one real trap: tools take project-relative paths, but a script
    sees the run folder as '.'. Saying so is cheaper than an agent losing three
    iterations to it."""
    system = context()[0].content
    assert "working directory" in system.lower()


def test_a_resumed_stage_is_told_it_is_a_retry_and_why_the_last_attempt_ended():
    messages = context(attempt=2, previous_reason="the PDF had no text layer")
    system = messages[0].content
    assert "attempt 2" in system.lower()
    assert "no text layer" in system


def test_a_first_attempt_carries_no_retry_wording():
    assert "attempt 2" not in context()[0].content.lower()
```

- [ ] **Step 2: Write `runtime/context.py`**

```python
from __future__ import annotations

from pydantic import BaseModel, Field

from wocai.models.types import Message


class Manifest(BaseModel):
    """What this stage can reach, as PATHS.

    SPEC §5: "a manifest of input/upstream files and prior-stage outputs
    (paths, not inlined content)". The agent reads what it decides it needs
    with read_file, which is also what keeps a 200-page PDF from ending the
    stage before its first tool call.
    """

    inputs: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()
    prior_outputs: tuple[str, ...] = ()
    run_files: tuple[str, ...] = ()
    workspace_files: tuple[str, ...] = ()
    stage_scripts: tuple[str, ...] = ()


WORKING_AGREEMENT = """\
How this works:

- Everything you do happens through tools. Nothing else has any effect.
- Paths in tools are project-relative, exactly as written below.
- run_script sets the script's working directory to your run folder, so inside
  a script that folder is '.' — a file you wrote at
  '{run_folder}/data.csv' is just 'data.csv' from the script's point of view.
- You can write in your workspace and in your run folder. Your workspace
  persists between runs; the run folder is this run's record.
- Scripts attached to your stages are read-only. To change one for this run,
  copy it into your workspace and edit the copy.
- If a script crashes you get the traceback back. Read it, fix it, run it
  again. That is expected, not a failure.
- Failed attempts stay on disk on purpose. Do not clean them up.
- If something you need does not exist, do not invent it. Say what is missing
  and which earlier stage or agent would produce it.
- When the stage is done, call finish_stage with the files you produced and an
  honest account of what you did — including what went wrong on the way. That
  account becomes this stage's section of the run report, which a human reads.
- If you truly cannot continue, call fail_stage and say what you tried and what
  would let it succeed.\
"""


def _section(title: str, paths: tuple[str, ...]) -> str:
    if not paths:
        return f"{title}:\n  (none)"
    listed = "\n".join(f"  {path}" for path in paths)
    return f"{title}:\n{listed}"


def build_stage_context(
    *,
    soul: str,
    rules: str,
    agent: str,
    stage_folder: str,
    position: tuple[int, int],
    run_folder: str,
    manifest: Manifest,
    attempt: int = 1,
    previous_reason: str | None = None,
) -> list[Message]:
    index, total = position
    retry = ""
    if attempt > 1:
        # Cheap, and the alternative is an agent repeating the approach that
        # already failed. Delta E.
        retry = (
            f"\n\nThis is attempt {attempt} at this stage. The previous attempt "
            f"ended because: {previous_reason or 'no reason was recorded'}. "
            "The files it produced are still in the run folder — look at them "
            "before you start again.\n"
        )

    system = "\n\n".join(
        [
            "You are an agent in Wocai. This is who you are:",
            soul,
            f"You are running stage {index} of {total} of your workflow: {stage_folder}.",
            "These are this stage's rules. They are the job:",
            rules,
            f"Your run folder for this run is {run_folder}.",
            "What you can reach:",
            "\n".join(
                [
                    _section("Files wired into this run", manifest.inputs),
                    _section("Outputs of upstream runs", manifest.upstream),
                    _section("Produced by earlier stages of this run", manifest.prior_outputs),
                    _section("Already in this run's folder", manifest.run_files),
                    _section("In your workspace", manifest.workspace_files),
                    _section("Scripts attached to this stage", manifest.stage_scripts),
                ]
            ),
            WORKING_AGREEMENT.format(run_folder=run_folder) + retry,
        ]
    )
    return [
        Message(role="system", content=system),
        Message(role="user", content=f"Run stage {stage_folder}."),
    ]
```

- [ ] **Step 3: Write the failing report tests**

`backend/tests/test_run_report.py`:

```python
from wocai.models.types import Usage
from wocai.runtime.report import log_line, report_header, stage_section


def section(**overrides) -> str:
    fields = dict(
        stage_folder="10-extract",
        when="2026-09-02",
        status="finished",
        attempt=1,
        report="Read 10 pages and wrote 175 items.",
        outputs=("agents/extractor/runs/r1/10-items.csv",),
        iterations=6,
        usage=Usage(prompt_tokens=9000, completion_tokens=1200),
        usage_known=True,
    )
    fields.update(overrides)
    return stage_section(**fields)


def test_the_heading_matches_the_house_style():
    """`## Stage <nn> — <date>`, inherited from Req_Extractor
    (archive/extractor/pipeline.md). A run report a human can read across
    projects is worth more than a prettier format here."""
    assert section().startswith("## Stage 10 — 2026-09-02\n")


def test_a_failed_stage_says_so_in_its_heading():
    """Delta F. A failed attempt that renders identically to a successful one
    is not a trail."""
    assert section(status="failed").startswith("## Stage 10 — 2026-09-02 (FAILED)")


def test_a_cancelled_stage_says_so_too():
    assert "(CANCELLED)" in section(status="cancelled")


def test_a_retry_is_numbered_so_two_attempts_do_not_look_like_one():
    assert "attempt 2" in section(attempt=2).lower()


def test_the_agents_own_words_are_reproduced_verbatim():
    """The report is the agent's account. Rewriting it would make the trail
    ours rather than the run's."""
    assert "Read 10 pages and wrote 175 items." in section()


def test_the_footer_records_outputs_iterations_and_spend():
    footer = section().strip().splitlines()[-1]
    assert "10-items.csv" in footer
    assert "6 iterations" in footer
    assert "9000" in footer and "1200" in footer


def test_an_unmetered_run_reports_unknown_rather_than_zero():
    """Delta I. A spend line reading "0 tokens" for a provider that never
    reported any is the report lying, which is the one thing it may not do."""
    footer = section(usage=Usage(), usage_known=False).strip().splitlines()[-1]
    assert "unknown" in footer.lower()
    assert "0 prompt" not in footer


def test_a_stage_with_no_outputs_says_none_rather_than_leaving_a_gap():
    assert "none" in section(outputs=()).strip().splitlines()[-1].lower()


def test_the_header_names_the_run_the_agent_and_the_model():
    header = report_header(
        run_id="20260902-101500", agent="extractor",
        model={"label": "zai", "name": "glm-5.3-flash"}, created_at="2026-09-02T10:15:00Z",
    )
    assert "20260902-101500" in header
    assert "extractor" in header
    assert "glm-5.3-flash" in header
    assert header.startswith("# ")


def test_a_log_line_is_one_timestamped_line():
    line = log_line("2026-09-02T10:15:03Z", "tool_call", "read_file {\"path\": \"a\"}")
    assert line.endswith("\n")
    assert line.count("\n") == 1
    assert "2026-09-02T10:15:03Z" in line
    assert "tool_call" in line


def test_a_log_line_never_breaks_the_one_line_per_event_rule():
    """run.log is read by tailing it; an embedded newline would split one event
    into two and make the trail unreadable at exactly the wrong moment."""
    line = log_line("2026-09-02T10:15:03Z", "tool_result", "Traceback:\nValueError: boom")
    assert line.count("\n") == 1
```

- [ ] **Step 4: Write `runtime/report.py`**

```python
from __future__ import annotations

from wocai.models.types import Usage

_SUFFIX = {"failed": " (FAILED)", "cancelled": " (CANCELLED)", "finished": ""}


def report_header(*, run_id: str, agent: str, model: dict[str, str], created_at: str) -> str:
    return (
        f"# Run Report — {agent} / {run_id}\n\n"
        f"Started: {created_at}\n"
        f"Model: {model.get('name', '?')} (configured as {model.get('label', '?')})\n"
    )


def stage_section(
    *,
    stage_folder: str,
    when: str,
    status: str,
    attempt: int,
    report: str,
    outputs: tuple[str, ...] | list[str],
    iterations: int,
    usage: Usage,
    usage_known: bool,
) -> str:
    """One `## Stage <nn> — <date>` section, in Req_Extractor's house style.

    Appended once per ATTEMPT, never rewritten: a resumed stage adds a second
    section rather than replacing the first, so the trail shows what actually
    happened rather than only how it ended (delta E/F).
    """
    number = stage_folder.split("-", 1)[0]
    retry = f" — attempt {attempt}" if attempt > 1 else ""
    listed = ", ".join(path.rsplit("/", 1)[-1] for path in outputs) or "none"
    spend = (
        f"{usage.prompt_tokens} prompt / {usage.completion_tokens} completion tokens"
        if usage_known
        # Not "0": the provider never reported usage, and a report that prints
        # a confident zero is worse than one that admits the gap.
        else "spend unknown (this provider does not report token usage)"
    )
    return (
        f"## Stage {number} — {when}{_SUFFIX.get(status, '')}{retry}\n\n"
        f"{report.strip()}\n\n"
        f"outputs: {listed}; {iterations} iterations; {spend}\n"
    )


def log_line(when: str, kind: str, detail: str) -> str:
    """One event, one line. run.log is tailed, so an embedded newline would
    split a single event across two and make the trail unreadable exactly when
    someone is reading it to find out what went wrong."""
    flattened = " ".join(detail.split())
    return f"{when} [{kind}] {flattened}\n"
```

- [ ] **Step 5: Run both test files**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_stage_context.py tests/test_run_report.py -v`
Expected: PASS.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---

## Task 10: Wiring resolution and the run manager

Delivers TASK-021 and TASK-022's writing half. This is where a graph becomes a
run: edges resolve to files, stages execute in order, the report and log
accumulate, and a failure halts at its stage keeping everything produced so far.

**Read before starting:** SPEC §5's run lifecycle in full, §12's error
handling, and deltas E, H and K.

**Files:**
- Create: `backend/wocai/runtime/wiring.py`, `backend/wocai/runtime/runs.py`
- Modify: `backend/wocai/store/store.py` (add `stage_folders`)
- Test: `backend/tests/test_wiring.py`, `backend/tests/test_run_manager.py`

**Interfaces:**
- Consumes: everything from Tasks 3, 5–9; `store.store.ProjectView`
- Produces:
  - `wiring.Wiring(inputs, upstream, outputs)`
  - `wiring.resolve_wiring(view, agent_path) -> Wiring`
  - `runs.RunManager(store, config, models, executor, emit=None)` with
    `async start(project, agent, author) -> RunState`,
    `async resume(project, agent, run_id, author) -> RunState`,
    `async cancel(project, agent, run_id) -> RunState`,
    `live_run_ids(project) -> set[str]`,
    `active_run_for(project, agent) -> str | None`
  - `ProjectStore.stage_folders(project_id, agent) -> list[str]`

### Wiring

- [ ] **Step 1: Write the failing wiring tests**

`backend/tests/test_wiring.py`:

```python
import pytest

from wocai.runtime.wiring import resolve_wiring
from wocai.store.paths import PathError
from wocai.store.store import CanvasView, NodeView, ProjectView
from wocai.store.canvas import Edge


def node(node_id: str, node_type: str, path: str, status: str = "ok") -> NodeView:
    return NodeView(
        id=node_id, type=node_type, path=path, position=None, parent=None,
        label=path.rsplit("/", 1)[-1], status=status,
    )


def view(nodes: list[NodeView], edges: list[Edge]) -> ProjectView:
    return ProjectView(id="demo", canvas=CanvasView(nodes=nodes, edges=edges), unplaced=[])


AGENT = node("a1", "agent", "agents/extractor")


def test_wired_inputs_are_collected():
    spec = node("i1", "input", "files/spec.pdf")
    resolved = resolve_wiring(
        view([AGENT, spec], [Edge(id="e1", source="i1", target="a1", type="data_in")]),
        "agents/extractor",
    )
    assert resolved.inputs == ("files/spec.pdf",)


def test_an_agent_with_no_wiring_resolves_to_nothing_rather_than_failing():
    """A workflow that only writes — a generator, a scaffolder — is legitimate."""
    resolved = resolve_wiring(view([AGENT], []), "agents/extractor")
    assert resolved.inputs == () and resolved.upstream == ()


def test_a_missing_input_file_refuses_the_run_and_names_the_file():
    spec = node("i1", "input", "files/spec.pdf", status="missing")
    with pytest.raises(PathError) as exc:
        resolve_wiring(
            view([AGENT, spec], [Edge(id="e1", source="i1", target="a1", type="data_in")]),
            "agents/extractor",
        )
    assert exc.value.code == "upstream_not_produced"
    assert "files/spec.pdf" in exc.value.message


def test_an_unproduced_upstream_output_names_the_agent_that_must_run_first():
    """Req_Extractor's rule, generalized (SPEC §5.1): stop and name what must
    run first. Never fabricate the missing artifact."""
    upstream = node("o1", "output", "agents/scanner/runs/pages.csv", status="placeholder")
    with pytest.raises(PathError) as exc:
        resolve_wiring(
            view([AGENT, upstream], [Edge(id="e1", source="o1", target="a1", type="chain")]),
            "agents/extractor",
        )
    assert exc.value.code == "upstream_not_produced"
    assert "scanner" in exc.value.message
    assert "run" in exc.value.message.lower()


def test_a_materialized_upstream_output_is_accepted():
    upstream = node("o1", "output", "agents/scanner/runs/20260902-090000/pages.csv", status="ok")
    resolved = resolve_wiring(
        view([AGENT, upstream], [Edge(id="e1", source="o1", target="a1", type="chain")]),
        "agents/extractor",
    )
    assert resolved.upstream == ("agents/scanner/runs/20260902-090000/pages.csv",)


def test_declared_outputs_are_this_agents_data_out_targets():
    out = node("o1", "output", "agents/extractor/runs/report.md", status="placeholder")
    other = node("o2", "output", "agents/scanner/runs/pages.csv", status="ok")
    resolved = resolve_wiring(
        view([AGENT, out, other], [Edge(id="e1", source="a1", target="o1", type="data_out")]),
        "agents/extractor",
    )
    assert resolved.outputs == ("agents/extractor/runs/report.md",)


def test_an_agent_that_is_not_on_the_canvas_is_not_found():
    with pytest.raises(PathError) as exc:
        resolve_wiring(view([], []), "agents/ghost")
    assert exc.value.code == "not_found"


def test_resolution_is_stable_and_sorted():
    """A run's recorded inputs must not depend on canvas.json's node order, or
    two identical runs produce different records."""
    b = node("i1", "input", "files/b.csv")
    a = node("i2", "input", "files/a.csv")
    resolved = resolve_wiring(
        view([AGENT, b, a], [
            Edge(id="e1", source="i1", target="a1", type="data_in"),
            Edge(id="e2", source="i2", target="a1", type="data_in"),
        ]),
        "agents/extractor",
    )
    assert resolved.inputs == ("files/a.csv", "files/b.csv")
```

- [ ] **Step 2: Write `runtime/wiring.py`**

```python
from __future__ import annotations

from pydantic import BaseModel

from wocai.store.paths import PathError
from wocai.store.store import NodeView, ProjectView


class Wiring(BaseModel):
    inputs: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


def resolve_wiring(view: ProjectView, agent_path: str) -> Wiring:
    """Turn edges into the files a run will actually receive (SPEC §5.1).

    A pure function over the project view — it needs no disk of its own,
    because the view already carries each node's `status` computed fresh from
    disk. That is what keeps the runtime from learning the folder layout.

    Refuses rather than proceeding when something wired in is not there.
    Req_Extractor's rule, generalized: stop and NAME what must run first. An
    agent handed a fabricated or silently-skipped input produces confident
    nonsense, which is worse than a run that will not start.
    """
    nodes = {node.id: node for node in view.canvas.nodes}
    agent = next((n for n in view.canvas.nodes if n.type == "agent" and n.path == agent_path), None)
    if agent is None:
        raise PathError("not_found", f"No agent node at {agent_path!r}")

    inputs: list[str] = []
    upstream: list[str] = []
    outputs: list[str] = []

    for edge in view.canvas.edges:
        if edge.type == "data_in" and edge.target == agent.id:
            inputs.append(_require_present(nodes[edge.source]))
        elif edge.type == "chain" and edge.target == agent.id:
            upstream.append(_require_produced(nodes[edge.source]))
        elif edge.type == "data_out" and edge.source == agent.id:
            outputs.append(nodes[edge.target].path)

    # Sorted so two runs of the same unchanged graph record the same wiring;
    # canvas.json's node order is an artifact of how it was built.
    return Wiring(
        inputs=tuple(sorted(inputs)),
        upstream=tuple(sorted(upstream)),
        outputs=tuple(sorted(outputs)),
    )


def _require_present(node: NodeView) -> str:
    if node.status != "ok":
        raise PathError(
            "upstream_not_produced",
            f"{node.path} is wired into this run but is not on disk. "
            "Restore the file or remove the connection.",
        )
    return node.path


def _require_produced(node: NodeView) -> str:
    if node.status == "ok":
        return node.path
    producer = node.path.split("/")[1] if node.path.startswith("agents/") else "the upstream agent"
    raise PathError(
        "upstream_not_produced",
        f"{node.path} has not been produced yet — run {producer!r} first.",
    )
```

### The run manager

- [ ] **Step 3: Write the failing run-manager tests**

`backend/tests/test_run_manager.py`. These drive the REAL store, executor,
toolset, loop and report against the scripted fake model — the only thing not
real is the provider.

```python
import asyncio
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, boom, fail, finish, say, tool
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author, Connect, CreateAgent, CreateOutput, CreateProject, CreateStage,
    ImportedFile, ImportFiles, UpdateAgentSettings,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


class OneModel:
    """A ModelManager stand-in returning the same scripted adapter every time."""

    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="k")
    )
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="report"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake", budgets={}), USER
    )
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(name="input.csv", content=b"a,b\n1,2\n")],
            position=Position(x=0, y=0),
        ),
        USER,
    )
    return store, config, tmp_path


def manager(store, config, model, events=None) -> RunManager:
    async def emit(project: str, state) -> None:
        if events is not None:
            events.append((project, state.run_id, state.status))

    return RunManager(
        store=store,
        config=config,
        models=OneModel(model),
        executor=ScriptExecutor(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=16_384),
        emit=emit,
    )


async def settle(run: RunManager) -> None:
    """Wait for every live run to finish. Runs are background tasks by design —
    starting one returns immediately so the UI can render "running"."""
    await asyncio.gather(*list(run._tasks.values()), return_exceptions=True)


async def test_a_two_stage_run_finishes_and_leaves_a_report(world):
    store, config, _ = world
    model = ScriptedModel([
        tool("write_file", path="agents/extractor/runs/{RUN}/10-items.csv", text="id\n1\n"),
        finish(["agents/extractor/runs/{RUN}/10-items.csv"], "Extracted one row."),
        finish([], "Nothing further to report."),
    ])
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert [stage.status for stage in final.stages] == ["finished", "finished"]
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert "## Stage 10 —" in report
    assert "## Stage 20 —" in report
    assert "Extracted one row." in report


```

**Implementation note — the `{RUN}` placeholder above is not literal.** Use the
callable form of `Reply` that
`tests/fake_llm.py` already supports: a reply function receives the
conversation, and the run folder is in the system message, so the helper can
read it back out. Write this helper at the top of the test module:

```python
import re


def with_run_folder(make_reply):
    """A scripted reply that needs the run folder, which only exists once the
    manager has minted a run id. The folder is stated in the system message,
    so the reply reads it back from the conversation it is handed."""

    def reply(messages):
        system = messages[0].content or ""
        found = re.search(r"run folder for this run is (\S+)", system)
        assert found, "the stage context no longer names the run folder"
        # The context states it in a sentence, so the capture picks up the
        # full stop. A path segment ending in "." is refused by
        # validate_segment, and the resulting tool error is a confusing way
        # to learn that a test helper mis-parsed a prompt.
        return make_reply(found.group(1).rstrip("."))

    return reply
```

and script the first test as:

```python
    model = ScriptedModel([
        with_run_folder(lambda run: tool("write_file", path=f"{run}/10-items.csv", text="id\n1\n")),
        with_run_folder(lambda run: finish([f"{run}/10-items.csv"], "Extracted one row.")),
        finish([], "Nothing further to report."),
    ])
```

Continue the test module with:

```python
async def test_a_failed_stage_halts_the_run_and_keeps_what_was_produced(world):
    """SPEC §5: a failed run halts at its stage and keeps every file produced
    so far, including failed attempts — that trail is the point."""
    store, config, _ = world
    model = ScriptedModel([
        with_run_folder(lambda run: tool("write_file", path=f"{run}/partial.csv", text="id\n")),
        fail("parsed it three ways", "a CSV with a header row"),
    ])
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert [stage.status for stage in final.stages] == ["failed", "pending"]
    assert "a CSV with a header row" in final.reason
    assert store.file_exists("demo", f"agents/extractor/runs/{state.run_id}/partial.csv")
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert "(FAILED)" in report


async def test_resuming_restarts_at_the_failed_stage_and_adds_a_second_section(world):
    store, config, _ = world
    failing = ScriptedModel([fail("nothing worked", "a different input")])
    runner = manager(store, config, failing)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    succeeding = ScriptedModel([finish([], "Worked this time."), finish([], "And the second stage.")])
    runner._models = OneModel(succeeding)
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert final.stages[0].attempts == 2
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert report.count("## Stage 10 —") == 2  # the failure and the retry both on the record
    assert "attempt 2" in report.lower()


async def test_a_finished_run_cannot_be_resumed(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    with pytest.raises(PathError) as exc:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert exc.value.code == "name_conflict"


async def test_a_second_run_for_the_same_agent_is_refused_while_one_is_live(world):
    store, config, _ = world
    gate = asyncio.Event()

    async def blocked(messages, tools):
        await gate.wait()
        return finish([], "done")

    class Blocking:
        label = "fake"
        complete = staticmethod(blocked)

    runner = manager(store, config, Blocking())
    await runner.start("demo", "extractor", USER)
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "run_in_progress"
    gate.set()
    await settle(runner)


async def test_a_missing_model_refuses_the_run_before_anything_is_created(world):
    store, config, _ = world
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model=None, budgets={}), USER
    )
    runner = manager(store, config, ScriptedModel([]))
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "model_not_configured"
    assert store.list_runs("demo", "extractor") == []


async def test_an_unproduced_upstream_refuses_the_run_and_creates_no_folder(world):
    """The run must not leave a half-made folder behind when it refuses."""
    store, config, _ = world
    await store.apply(CreateAgent(project="demo", name="scanner", position=Position(x=0, y=0)), USER)
    created = await store.apply(
        CreateOutput(project="demo", agent="scanner", filename="pages.csv", position=Position(x=0, y=0)),
        USER,
    )
    view = store.get_project("demo")
    scanner = next(n for n in view.canvas.nodes if n.path == "agents/scanner")
    extractor = next(n for n in view.canvas.nodes if n.path == "agents/extractor")
    await store.apply(
        Connect(project="demo", source=scanner.id, target=created.node_id, type="data_out"), USER
    )
    await store.apply(
        Connect(project="demo", source=created.node_id, target=extractor.id, type="chain"), USER
    )
    runner = manager(store, config, ScriptedModel([]))
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "upstream_not_produced"
    assert "scanner" in exc.value.message
    assert store.list_runs("demo", "extractor") == []


async def test_an_infrastructure_failure_fails_the_run_with_the_cause_named(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([boom("unreachable", "provider is down")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert "unreachable" in final.reason.lower() or "down" in final.reason.lower()


async def test_a_budget_breach_ends_the_run_loudly(world):
    store, config, _ = world
    await store.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor", model="fake",
            budgets={"stage_token_budget": 20, "max_iterations": 50},
        ),
        USER,
    )
    runner = manager(store, config, ScriptedModel([say("thinking", prompt=15, completion=10)] * 3))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert "budget" in final.reason.lower() or "token" in final.reason.lower()


async def test_cancelling_a_run_records_it_as_cancelled(world):
    store, config, _ = world
    started = asyncio.Event()
    release = asyncio.Event()

    class Hanging:
        label = "fake"

        async def complete(self, messages, tools):
            started.set()
            await release.wait()
            return finish([], "never reached")

    runner = manager(store, config, Hanging())
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)
    cancelled = await runner.cancel("demo", "extractor", state.run_id)
    assert cancelled.status == "cancelled"
    release.set()
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "cancelled"
    assert runner.active_run_for("demo", "extractor") is None


async def test_every_status_change_is_emitted(world):
    store, config, _ = world
    events: list[tuple[str, str, str]] = []
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]), events)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    statuses = [status for _, run_id, status in events if run_id == state.run_id]
    assert statuses[0] == "running"
    assert statuses[-1] == "finished"


async def test_the_run_log_records_the_loop(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    log = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert "[iteration]" in log
    assert "[tool_call]" in log
    assert log.endswith("\n")
```

- [ ] **Step 4: Add `stage_folders` to the store**

```python
    def stage_folders(self, project_id: str, agent: str) -> list[str]:
        """Stage folder names in execution order.

        Order comes from the folder number prefix on disk, never from
        canvas.json's array order — the numbers ARE the order (SPEC §2), and
        a reorder renames folders rather than rewriting the canvas.
        """
        root = self.project_root(project_id)
        validate_segment(agent)
        workflow = root / "agents" / agent / "workflow"
        if not workflow.is_dir():
            raise PathError("not_found", f"Agent {agent!r} has no workflow")
        return [
            name
            for _, name in sorted(
                (parse_stage_folder(entry.name)[0], entry.name)
                for entry in workflow.iterdir()
                if entry.is_dir()
            )
        ]
```

- [ ] **Step 5: Write `runtime/runs.py`**

```python
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from wocai.models.types import ModelError, Usage
from wocai.runtime.context import Manifest, build_stage_context
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.loop import Budget, LoopEvent, LoopOutcome, run_loop
from wocai.runtime.report import log_line, report_header, stage_section
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import AgentToolset
from wocai.runtime.wiring import Wiring, resolve_wiring
from wocai.store.commands import AppendFile, Author, CreateRunFolder, WriteRunState
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.runstate import (
    RUN_LOG_FILE,
    RUN_REPORT_FILE,
    RunState,
    StageState,
    run_dir,
)
from wocai.store.store import ProjectStore

RESUMABLE = {"failed", "interrupted", "cancelled"}


def _now() -> str:
    """UTC, always. A project folder travels between machines (SPEC §3); a run
    report in local time lies about itself after the trip."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class RunManager:
    """Turns a graph into a run and drives it (SPEC §5).

    A run is a background asyncio task: `start` returns as soon as the run
    folder exists and the first state is written, so the UI renders "running"
    immediately rather than holding an HTTP request open for minutes.
    """

    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        models,
        executor: ScriptExecutor,
        emit=None,
    ) -> None:
        self._store = store
        self._config = config
        self._models = models
        self._executor = executor
        self._emit = emit
        self._tasks: dict[str, asyncio.Task] = {}
        self._inner: dict[str, asyncio.Task] = {}

    # -- public -------------------------------------------------------

    def live_run_ids(self, project: str) -> set[str]:
        prefix = f"{project}/"
        return {key.split("/")[2] for key in self._tasks if key.startswith(prefix)}

    def active_run_for(self, project: str, agent: str) -> str | None:
        prefix = f"{project}/{agent}/"
        return next((key.split("/")[2] for key in self._tasks if key.startswith(prefix)), None)

    async def start(self, project: str, agent: str, author: Author) -> RunState:
        wiring, model_label = self._preflight(project, agent)
        entry = self._config.entry(model_label)
        run_id = self._mint_run_id(project, agent)
        stages = self._store.stage_folders(project, agent)
        if not stages:
            raise PathError(
                "upstream_not_produced",
                f"Agent {agent!r} has no stages — add one before running it.",
            )

        state = RunState(
            run_id=run_id,
            project=project,
            agent=agent,
            status="running",
            created_at=_now(),
            model={"label": entry.label, "name": entry.model},
            inputs=list(wiring.inputs),
            upstream=list(wiring.upstream),
            stages=[StageState(folder=folder) for folder in stages],
        )
        await self._store.apply(
            CreateRunFolder(project=project, agent=agent, run_id=run_id), author
        )
        await self._append(
            project, agent, run_id, RUN_REPORT_FILE,
            report_header(run_id=run_id, agent=agent, model=state.model, created_at=state.created_at),
            author,
        )
        await self._persist(state, author)
        self._spawn(state, wiring, author, from_index=0)
        return state

    async def resume(self, project: str, agent: str, run_id: str, author: Author) -> RunState:
        if self.active_run_for(project, agent):
            raise PathError("run_in_progress", f"Agent {agent!r} already has a run in progress")
        state = self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))
        if state.status not in RESUMABLE:
            raise PathError(
                "name_conflict",
                f"Run {run_id} is {state.status} — only a failed, interrupted or "
                "cancelled run can be resumed.",
            )
        index = next(
            (i for i, stage in enumerate(state.stages) if stage.status not in ("finished", "skipped")),
            None,
        )
        if index is None:
            raise PathError("name_conflict", f"Run {run_id} has no unfinished stage to resume")

        # Re-resolve wiring (delta E): SPEC §6's repair flow explicitly fixes a
        # bad input or a bad connection and then re-runs from the failed stage,
        # which only works if the graph is read again here.
        wiring, model_label = self._preflight(project, agent)
        current = self._store.stage_folders(project, agent)
        if state.stages[index].folder not in current:
            raise PathError(
                "not_found",
                f"Stage {state.stages[index].folder!r} no longer exists — it was renamed "
                "or deleted since this run failed. Start a new run instead.",
            )
        entry = self._config.entry(model_label)
        state = state.model_copy(
            update={
                "status": "running",
                "resumed_at": _now(),
                "reason": None,
                "inputs": list(wiring.inputs),
                "upstream": list(wiring.upstream),
                "model": {"label": entry.label, "name": entry.model},
            }
        )
        await self._persist(state, author)
        self._spawn(state, wiring, author, from_index=index)
        return state

    async def cancel(self, project: str, agent: str, run_id: str) -> RunState:
        key = f"{project}/{agent}/{run_id}"
        inner = self._inner.get(key)
        if inner is None:
            raise PathError("not_found", f"Run {run_id} is not running")
        inner.cancel()
        task = self._tasks.get(key)
        if task is not None:
            await asyncio.wait([task])
        return self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))

    # -- internals ----------------------------------------------------

    def _preflight(self, project: str, agent: str) -> tuple[Wiring, str]:
        """Everything that can refuse a run, before anything is created.

        Order matters: a run that fails its preflight must leave NO folder
        behind, or the run list fills with empty runs that never happened.
        """
        settings = self._store.agent_settings(project, agent)
        if not settings.model:
            raise PathError(
                "model_not_configured",
                f"Agent {agent!r} has no model. Choose one in the agent's settings.",
            )
        self._config.entry(settings.model)  # 404 now rather than mid-run
        wiring = resolve_wiring(self._store.get_project(project), f"agents/{agent}")
        if self.active_run_for(project, agent):
            raise PathError("run_in_progress", f"Agent {agent!r} already has a run in progress")
        return wiring, settings.model

    def _mint_run_id(self, project: str, agent: str) -> str:
        base = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        existing = {run.run_id for run in self._store.list_runs(project, agent)}
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    def _spawn(self, state: RunState, wiring: Wiring, author: Author, from_index: int) -> None:
        key = f"{state.project}/{state.agent}/{state.run_id}"

        async def supervise() -> None:
            inner = asyncio.create_task(self._drive(state, wiring, author, from_index))
            self._inner[key] = inner
            try:
                await inner
            except asyncio.CancelledError:
                # The INNER task was cancelled by `cancel()`; this supervisor
                # was not, so it can still await the writes that record it.
                # Driving cancellation this way is what makes "cancelled"
                # honest — the alternative is a status written by a task that
                # is itself being torn down.
                await self._finish(state, "cancelled", "Cancelled by the user", author)
            finally:
                self._inner.pop(key, None)
                self._tasks.pop(key, None)

        self._tasks[key] = asyncio.create_task(supervise())

    async def _drive(
        self, state: RunState, wiring: Wiring, author: Author, from_index: int
    ) -> None:
        await self._notify(state)
        defaults = self._config.app_settings().defaults
        settings = self._store.agent_settings(state.project, state.agent)
        budget = Budget(
            max_iterations=settings.budgets.max_iterations or defaults.max_iterations,
            stage_token_budget=settings.budgets.stage_token_budget or defaults.stage_token_budget,
        )
        adapter = self._models.adapter_for(state.model["label"])
        produced: list[str] = []

        for index in range(from_index, len(state.stages)):
            stage = state.stages[index]
            stage.status = "running"
            stage.attempts += 1
            stage.started_at = _now()
            await self._persist(state, author)

            try:
                outcome = await self._run_stage(
                    state, wiring, stage, index, budget, adapter, produced, author
                )
            except ModelError as exc:
                # SPEC §5's third failure cause. The cause is named, not
                # flattened into "the run failed".
                stage.status = "failed"
                stage.finished_at = _now()
                stage.reason = f"{exc.kind}: {exc.message}"
                await self._write_section(state, stage, "The model call did not complete.", author)
                await self._finish(state, "failed", stage.reason, author)
                return

            stage.finished_at = _now()
            stage.iterations += outcome.iterations
            stage.usage = stage.usage + outcome.usage
            stage.usage_known = stage.usage_known and outcome.usage_known
            state.usage = state.usage + outcome.usage
            state.usage_known = state.usage_known and outcome.usage_known

            if outcome.status == "finished":
                stage.status = "finished"
                stage.outputs = outcome.outputs
                produced.extend(outcome.outputs)
                await self._write_section(state, stage, outcome.report or "", author)
                await self._persist(state, author)
                continue

            stage.status = "failed"
            stage.reason = outcome.reason
            await self._write_section(state, stage, outcome.report or outcome.reason or "", author)
            await self._finish(state, "failed", outcome.reason, author)
            return

        await self._finish(state, "finished", None, author)

    async def _run_stage(
        self, state, wiring, stage, index, budget, adapter, produced, author
    ) -> LoopOutcome:
        folder = f"agents/{state.agent}/workflow/{stage.folder}"
        run_folder = run_dir(state.agent, state.run_id)
        messages = build_stage_context(
            soul=self._store.read_file(state.project, f"agents/{state.agent}/soul.md").text or "",
            rules=self._store.read_file(state.project, f"{folder}/rules.md").text or "",
            agent=state.agent,
            stage_folder=stage.folder,
            position=(index + 1, len(state.stages)),
            run_folder=run_folder,
            manifest=Manifest(
                inputs=tuple(wiring.inputs),
                upstream=tuple(wiring.upstream),
                prior_outputs=tuple(produced),
                run_files=tuple(self._safe_list(state.project, run_folder)),
                workspace_files=tuple(
                    self._safe_list(state.project, f"agents/{state.agent}/workspace")
                ),
                stage_scripts=tuple(self._safe_list(state.project, f"{folder}/scripts")),
            ),
            attempt=stage.attempts,
            previous_reason=stage.reason,
        )
        toolset = AgentToolset(
            store=self._store,
            scope=AgentScope(
                project_root=self._store.project_root(state.project),
                agent=state.agent,
                run_id=state.run_id,
                inputs=tuple(wiring.inputs),
                upstream=tuple(wiring.upstream),
            ),
            executor=self._executor,
            project=state.project,
            agent=state.agent,
            run_id=state.run_id,
            author=author,
        )

        async def observe(event: LoopEvent) -> None:
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE,
                log_line(_now(), event.kind, f"{stage.folder} #{event.iteration} {event.detail}"),
                author,
            )

        return await run_loop(
            adapter=adapter, messages=messages, toolset=toolset, budget=budget, observer=observe
        )

    def _safe_list(self, project: str, relpath: str) -> list[str]:
        try:
            return self._store.list_dir(project, relpath)
        except PathError:
            return []

    async def _write_section(self, state, stage, report: str, author: Author) -> None:
        await self._append(
            state.project, state.agent, state.run_id, RUN_REPORT_FILE,
            "\n"
            + stage_section(
                stage_folder=stage.folder,
                when=_today(),
                status=stage.status,
                attempt=stage.attempts,
                report=report or "(the agent recorded no account of this stage)",
                outputs=tuple(stage.outputs),
                iterations=stage.iterations,
                usage=stage.usage,
                usage_known=stage.usage_known,
            ),
            author,
        )

    async def _finish(self, state: RunState, status: str, reason: str | None, author: Author) -> None:
        state.status = status  # type: ignore[assignment]
        state.finished_at = _now()
        state.reason = reason
        if status == "cancelled":
            for stage in state.stages:
                if stage.status == "running":
                    stage.status = "cancelled"
                    stage.finished_at = state.finished_at
        await self._persist(state, author)

    async def _persist(self, state: RunState, author: Author) -> None:
        await self._store.apply(
            WriteRunState(
                project=state.project, agent=state.agent, run_id=state.run_id, state=state
            ),
            author,
        )
        await self._notify(state)

    async def _append(
        self, project: str, agent: str, run_id: str, name: str, text: str, author: Author
    ) -> None:
        await self._store.apply(
            AppendFile(project=project, path=f"{run_dir(agent, run_id)}/{name}", text=text),
            author,
        )

    async def _notify(self, state: RunState) -> None:
        if self._emit is not None:
            await self._emit(state.project, state)
```

- [ ] **Step 6: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_wiring.py tests/test_run_manager.py -v`
Expected: PASS.

The run-manager tests exercise real subprocesses and real disk. If one hangs,
suspect the executor's output draining (Task 5) before suspecting this file —
a blocked pipe shows up here first because this is the first test that runs a
script under a real loop.

- [ ] **Step 7: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---

## Task 11: Output materialization, canvas linking, and run deletion

Delivers TASK-023. A run's files become Output nodes on the canvas, and
deleting a run puts the canvas back to a truthful state rather than leaving
nodes pointing at a folder that no longer exists.

**Read before starting:** SPEC §2 (Outputs), §5.5, §12 ("the canvas never
lies"), and deltas B, G and N.

**Files:**
- Modify: `backend/wocai/store/commands.py`, `backend/wocai/runtime/runs.py`
- Test: `backend/tests/test_materialize.py`

**Interfaces:**
- Consumes: `store.runstate.RUNTIME_OWNED`, `ProjectStore.list_runs`
- Produces: `commands.MaterializeOutputs(project, agent, run_id, files)`,
  `commands.DeleteRun(project, agent, run_id)`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_materialize.py`:

```python
from pathlib import Path

import pytest

from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author, CreateAgent, CreateOutput, CreateProject, CreateRunFolder,
    DeleteRun, MaterializeOutputs, WriteFile, WriteRunState,
)
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStore

USER = Author()
RUNNER = Author(kind="agent_run", id="r1")
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    return made


async def make_run(store: ProjectStore, run_id: str, files: dict[str, str], status: str = "finished"):
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), RUNNER)
    for name, text in files.items():
        await store.apply(
            WriteFile(project="demo", path=f"agents/extractor/runs/{run_id}/{name}", text=text),
            RUNNER,
        )
    await store.apply(
        WriteRunState(
            project="demo", agent="extractor", run_id=run_id,
            state=RunState(
                run_id=run_id, project="demo", agent="extractor", status=status,
                created_at=f"2026-09-02T10:{run_id[-2:]}:00Z",
                stages=[StageState(folder="10-extract", status="finished")],
            ),
        ),
        RUNNER,
    )


def output_nodes(store: ProjectStore) -> dict[str, str]:
    canvas = read_canvas(store.project_root("demo"))
    return {node.id: node.path for node in canvas.nodes if node.type == "output"}


async def test_a_placeholder_resolves_to_the_file_the_run_produced(store):
    """SPEC §2: an Output wired before any run "renders as a placeholder until
    a run materializes the file"."""
    created = await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    await make_run(store, "20260902-1000", {"report.md": "# done"})
    await store.apply(
        MaterializeOutputs(
            project="demo", agent="extractor", run_id="20260902-1000",
            files=["agents/extractor/runs/20260902-1000/report.md"],
        ),
        RUNNER,
    )
    assert output_nodes(store)[created.node_id] == "agents/extractor/runs/20260902-1000/report.md"
    node = next(n for n in store.get_project("demo").canvas.nodes if n.id == created.node_id)
    assert node.status == "ok"


async def test_a_later_run_repoints_the_same_node_rather_than_adding_another(store):
    created = await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    for run_id in ("20260902-1000", "20260902-1100"):
        await make_run(store, run_id, {"report.md": f"# {run_id}"})
        await store.apply(
            MaterializeOutputs(
                project="demo", agent="extractor", run_id=run_id,
                files=[f"agents/extractor/runs/{run_id}/report.md"],
            ),
            RUNNER,
        )
    nodes = output_nodes(store)
    assert len(nodes) == 1
    assert nodes[created.node_id] == "agents/extractor/runs/20260902-1100/report.md"


async def test_a_declared_file_with_no_placeholder_waiting_gets_a_new_node(store):
    """A stage may declare an output nobody wired a placeholder for. The
    command links whatever it is handed; deciding WHICH files reach it is the
    run manager's job (delta B), not this command's."""
    await make_run(store, "20260902-1000", {"surprise.csv": "a\n"})
    await store.apply(
        MaterializeOutputs(
            project="demo", agent="extractor", run_id="20260902-1000",
            files=["agents/extractor/runs/20260902-1000/surprise.csv"],
        ),
        RUNNER,
    )
    assert list(output_nodes(store).values()) == [
        "agents/extractor/runs/20260902-1000/surprise.csv"
    ]


async def test_new_nodes_are_placed_beside_their_agent_not_stacked_at_the_origin(store):
    await store.apply(CreateAgent(project="demo", name="second", position=Position(x=500, y=300)), USER)
    await store.apply(CreateRunFolder(project="demo", agent="second", run_id="r1"), RUNNER)
    await store.apply(
        WriteFile(project="demo", path="agents/second/runs/r1/a.csv", text="x"), RUNNER
    )
    await store.apply(
        MaterializeOutputs(
            project="demo", agent="second", run_id="r1", files=["agents/second/runs/r1/a.csv"]
        ),
        RUNNER,
    )
    canvas = read_canvas(store.project_root("demo"))
    node = next(n for n in canvas.nodes if n.type == "output")
    assert node.position.x > 500


async def test_materializing_a_file_outside_the_run_folder_is_refused(store):
    await make_run(store, "20260902-1000", {})
    with pytest.raises(PathError):
        await store.apply(
            MaterializeOutputs(
                project="demo", agent="extractor", run_id="20260902-1000",
                files=["agents/extractor/soul.md"],
            ),
            RUNNER,
        )


async def test_deleting_a_run_removes_the_folder(store):
    await make_run(store, "20260902-1000", {"report.md": "# done"})
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="20260902-1000"), USER)
    assert not store.project_root("demo").joinpath("agents/extractor/runs/20260902-1000").exists()


async def test_deleting_a_run_repoints_its_outputs_at_the_newest_remaining_one(store):
    """Consistent with the "latest successful run" rule the Output node
    already follows — the node keeps meaning "this agent's report", not
    "the report from the run you just deleted"."""
    created = await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    for run_id in ("20260902-1000", "20260902-1100"):
        await make_run(store, run_id, {"report.md": f"# {run_id}"})
        await store.apply(
            MaterializeOutputs(
                project="demo", agent="extractor", run_id=run_id,
                files=[f"agents/extractor/runs/{run_id}/report.md"],
            ),
            RUNNER,
        )
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="20260902-1100"), USER)
    assert output_nodes(store)[created.node_id] == "agents/extractor/runs/20260902-1000/report.md"


async def test_deleting_the_only_run_returns_the_node_to_a_placeholder(store):
    """Not deleted: the wiring the user drew is still what they meant. The node
    goes back to saying "not produced yet", which is the truth again."""
    created = await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    await make_run(store, "20260902-1000", {"report.md": "# done"})
    await store.apply(
        MaterializeOutputs(
            project="demo", agent="extractor", run_id="20260902-1000",
            files=["agents/extractor/runs/20260902-1000/report.md"],
        ),
        RUNNER,
    )
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="20260902-1000"), USER)
    assert output_nodes(store)[created.node_id] == "agents/extractor/runs/report.md"
    node = next(n for n in store.get_project("demo").canvas.nodes if n.id == created.node_id)
    assert node.status == "placeholder"


async def test_a_node_created_by_a_run_is_dropped_when_that_run_goes(store):
    """It had no placeholder to fall back to — it only ever meant "this file
    from that run", and that file is gone."""
    await make_run(store, "20260902-1000", {"surprise.csv": "a\n"})
    await store.apply(
        MaterializeOutputs(
            project="demo", agent="extractor", run_id="20260902-1000",
            files=["agents/extractor/runs/20260902-1000/surprise.csv"],
        ),
        RUNNER,
    )
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="20260902-1000"), USER)
    assert output_nodes(store) == {}


async def test_a_failed_run_is_not_a_source_to_fall_back_to(store):
    created = await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    await make_run(store, "20260902-1000", {"report.md": "# partial"}, status="failed")
    await make_run(store, "20260902-1100", {"report.md": "# good"})
    await store.apply(
        MaterializeOutputs(
            project="demo", agent="extractor", run_id="20260902-1100",
            files=["agents/extractor/runs/20260902-1100/report.md"],
        ),
        RUNNER,
    )
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="20260902-1100"), USER)
    # The failed run has the file, but a failed run's output is not this
    # agent's answer — falling back to it would quietly present a broken
    # result as the current one.
    assert output_nodes(store)[created.node_id] == "agents/extractor/runs/report.md"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_materialize.py -v`
Expected: FAIL — `ImportError: cannot import name 'MaterializeOutputs'`

- [ ] **Step 3: Write the two commands in `store/commands.py`**

One import to add for `_successful_runs`'s tolerance of a corrupt run file:

```python
from pydantic import ValidationError
```

(`shutil`, `RunState`, `RUN_STATE_FILE`, `run_dir` and `runs_dir` arrived with
Task 3.)

```python
class MaterializeOutputs(Command):
    project: str
    agent: str
    run_id: str
    files: list[str]  # project-relative, inside this run's folder


class DeleteRun(Command):
    project: str
    agent: str
    run_id: str


# Enough clearance that a materialized Output does not land on top of the agent
# node it came from — a node created underneath another cannot be selected.
_OUTPUT_OFFSET = Position(x=320, y=40)
_OUTPUT_STACK = 90


def _materialize_outputs(root: Path, canvas: Canvas, cmd: MaterializeOutputs) -> CommandResult:
    """Link a finished run's files to the canvas (SPEC §5.5).

    Three cases, in order:
      1. a placeholder for this agent with the same filename → repoint it;
      2. an Output already pointing at that filename in an EARLIER run of this
         agent → repoint it forward, so "the report" keeps meaning the latest one;
      3. nothing matches → create a node.

    `files` is exactly what the run declared through `finish_stage`; the run
    manager filters before calling (delta B). This command links what it is
    given and does not go looking in the run folder itself.

    Phase 2 always repoints to the run that just finished, which overwrites a
    manual RepointNode a user may have made on that node. TASK-045 (Phase 5)
    adds pinning and replaces this rule; until then "latest run wins" is the
    behavior, stated here rather than discovered.
    """
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    prefix = f"{run_dir(cmd.agent, cmd.run_id)}/"
    placeholder_root = f"{runs_dir(cmd.agent)}/"
    agent_node = next(
        (n for n in canvas.nodes if n.type == "agent" and n.path == f"agents/{cmd.agent}"), None
    )
    base = agent_node.position if agent_node and agent_node.position else Position(x=0, y=0)
    changed: list[str] = []

    for index, path in enumerate(sorted(cmd.files)):
        if not path.startswith(prefix):
            raise PathError(
                "path_outside_project",
                f"{path!r} is not inside run {cmd.run_id!r}'s folder",
            )
        resolve_in_project(root, path)
        name = path[len(prefix):]

        target = _match_output_node(canvas, placeholder_root, name, path)
        if target is not None:
            target.path = path
        else:
            canvas.nodes.append(
                Node(
                    id=new_id("n"),
                    type="output",
                    path=path,
                    position=Position(
                        x=base.x + _OUTPUT_OFFSET.x,
                        y=base.y + _OUTPUT_OFFSET.y + index * _OUTPUT_STACK,
                    ),
                )
            )
        changed.append(path)

    return CommandResult(changed_paths=changed)


def _match_output_node(canvas: Canvas, placeholder_root: str, name: str, path: str) -> Node | None:
    placeholder = f"{placeholder_root}{name}"
    for node in canvas.nodes:
        if node.type == "output" and node.path == placeholder:
            return node
    for node in canvas.nodes:
        if (
            node.type == "output"
            and node.path.startswith(placeholder_root)
            and node.path != path
            and node.path.rsplit("/", 1)[-1] == name
        ):
            return node
    return None


def _delete_run(root: Path, canvas: Canvas, cmd: DeleteRun) -> CommandResult:
    """Remove a run and put every node that pointed into it back to the truth.

    SPEC §7: run files are not undoable, and "runs are deleted explicitly
    instead" — this is that escape hatch, so it is deliberately NOT itself
    undoable (delta G).
    """
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    relpath = run_dir(cmd.agent, cmd.run_id)
    target = resolve_in_project(root, relpath)
    if not target.is_dir():
        raise PathError("not_found", f"No run {cmd.run_id!r} for agent {cmd.agent!r}")

    doomed_prefix = f"{relpath}/"
    affected = [
        node for node in canvas.nodes if node.type == "output" and node.path.startswith(doomed_prefix)
    ]
    shutil.rmtree(target)

    survivors = _successful_runs(root, cmd.agent)
    keep: list[Node] = []
    for node in affected:
        name = node.path[len(doomed_prefix):]
        replacement = next(
            (
                f"{run_dir(cmd.agent, run_id)}/{name}"
                for run_id in survivors
                if (root / run_dir(cmd.agent, run_id) / name).is_file()
            ),
            None,
        )
        if replacement is not None:
            node.path = replacement
        elif any(edge.target == node.id for edge in canvas.edges):
            # Wired by a human, so the wiring is still what they meant: it goes
            # back to a placeholder ("not produced yet"), which is true again.
            node.path = f"{runs_dir(cmd.agent)}/{name}"
        else:
            # Created by the run itself and never wired: it only ever meant
            # "this file from that run", and there is no longer such a thing.
            keep.append(node)

    if keep:
        doomed_ids = {node.id for node in keep}
        canvas.nodes = [node for node in canvas.nodes if node.id not in doomed_ids]
        canvas.edges = [
            edge
            for edge in canvas.edges
            if edge.source not in doomed_ids and edge.target not in doomed_ids
        ]
    return CommandResult(changed_paths=[relpath])


def _successful_runs(root: Path, agent: str) -> list[str]:
    """Finished runs, newest first. A failed run's file is not this agent's
    answer, so it is never fallen back to — presenting a broken result as the
    current one is exactly the kind of quiet lie SPEC §12 forbids."""
    runs_root = root / runs_dir(agent)
    if not runs_root.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(runs_root.iterdir(), reverse=True):
        state_file = entry / RUN_STATE_FILE
        if not entry.is_dir() or not state_file.is_file():
            continue
        try:
            state = RunState.model_validate_json(state_file.read_text(encoding="utf-8"))
        except ValidationError:
            continue
        if state.status == "finished":
            found.append(entry.name)
    return found


CANVAS_HANDLERS[MaterializeOutputs] = _materialize_outputs
CANVAS_HANDLERS[DeleteRun] = _delete_run
```

- [ ] **Step 4: Call materialization from the run manager**

One import to add to `runs.py`:

```python
from wocai.store.commands import MaterializeOutputs
```


In `runs.py`'s `_drive`, after a stage finishes, and again when the run
finishes, link what the run produced. Declared outputs plus every other
top-level file in the run folder that the runtime does not own — SPEC §5.5 is
explicit that undeclared-but-produced files get nodes too (see delta B, which
records the risk and the alternative).

```python
    async def _materialize(self, state: RunState, author: Author) -> None:
        """Link only what the agent DECLARED through finish_stage.

        SPEC §5.5 says undeclared-but-produced files get nodes too; the user
        ruled otherwise on 2026-09-03 (delta B) and this follows the ruling. A
        stage that leaves `v1.py`, `tmp.csv` and three debugging dumps would
        otherwise put five boxes on the canvas per run, and the canvas is the
        thing being read.

        Nothing is hidden by this: the files are still on disk, the run report
        names them, and `ProjectStore._unplaced` lists them in the tray.
        """
        declared = sorted({path for stage in state.stages for path in stage.outputs})
        if not declared:
            return
        await self._store.apply(
            MaterializeOutputs(
                project=state.project, agent=state.agent, run_id=state.run_id, files=declared
            ),
            author,
        )
```

Call it from `_finish` for every terminal status **except** when nothing was
produced. A failed run's files still get linked: SPEC §5 keeps every file a
failed run produced, and a trail nobody can see on the canvas is half a trail.

- [ ] **Step 5: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_materialize.py tests/test_run_manager.py -v`
Expected: PASS.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---

## Task 12: The run API

Delivers TASK-024's backend half. Every run operation the UI and, in Phase 3,
the Assistant need — through the same routes, because there is one write path.

**Files:**
- Create: `backend/wocai/api/runs.py`
- Modify: `backend/wocai/main.py`, `backend/wocai/api/deps.py`,
  `backend/wocai/api/__init__.py`, `backend/tests/test_api.py` (route count)
- Test: `backend/tests/test_run_api.py`

**Interfaces:**
- Consumes: `runtime.runs.RunManager`, `store.runstate.RunState`
- Produces: `api.runs.RunView`, `api.deps.get_runs`, the seven run routes

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_run_api.py`:

```python
import asyncio
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import ScriptedModel, finish
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry


class OneModel(ModelManager):
    def __init__(self, config: ConfigStore, adapter) -> None:
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
async def running_app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="k"))
    model = ScriptedModel([finish([], "Stage done."), finish([], "Second stage done.")])
    app = create_app(model_manager=OneModel(config, model))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        for name in ("extract", "report"):
            await http.post("/api/projects/demo/agents/extractor/stages", json={"name": name})
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
        )
        yield http, app


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


async def test_starting_a_run_returns_immediately_with_a_run_view(running_app):
    """A run takes minutes. The POST must not hold the request open for them —
    it returns the run, and progress arrives over the WebSocket."""
    http, app = running_app
    response = await http.post("/api/projects/demo/agents/extractor/runs")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in ("running", "pending")
    assert body["agent_path"] == "agents/extractor"
    assert body["model"]["name"] == "fake-1"
    assert len(body["stages"]) == 2
    await settle(app)


async def test_a_finished_run_is_readable_afterwards(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    body = (await http.get(f"/api/projects/demo/agents/extractor/runs/{run_id}")).json()
    assert body["status"] == "finished"
    assert [stage["status"] for stage in body["stages"]] == ["finished", "finished"]


async def test_runs_are_listed_per_agent_and_per_project(running_app):
    http, app = running_app
    await http.post("/api/projects/demo/agents/extractor/runs")
    await settle(app)
    per_agent = (await http.get("/api/projects/demo/agents/extractor/runs")).json()["runs"]
    per_project = (await http.get("/api/projects/demo/runs")).json()["runs"]
    assert len(per_agent) == 1
    assert [run["run_id"] for run in per_project] == [run["run_id"] for run in per_agent]


async def test_an_agent_with_no_model_is_refused_with_a_pointer_to_settings(running_app):
    http, _ = running_app
    await http.patch(
        "/api/projects/demo/agents/extractor/settings",
        json={"model": None, "budgets": {"stage_token_budget": None, "max_iterations": None}},
    )
    response = await http.post("/api/projects/demo/agents/extractor/runs")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "model_not_configured"
    assert "settings" in error["message"].lower()


async def test_deleting_a_run_that_is_still_running_is_refused(running_app):
    """Deleting the folder under a live run would have it writing into a
    directory that no longer exists, mid-stage."""
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    # The run may already be finished; only assert when it is genuinely live.
    if app.state.runs.active_run_for("demo", "extractor"):
        response = await http.delete(f"/api/projects/demo/agents/extractor/runs/{run_id}")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "run_in_progress"
    await settle(app)


async def test_deleting_a_finished_run_removes_it(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    assert (await http.delete(f"/api/projects/demo/agents/extractor/runs/{run_id}")).status_code == 200
    assert (await http.get("/api/projects/demo/agents/extractor/runs")).json()["runs"] == []


async def test_resuming_a_finished_run_is_refused(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    response = await http.post(f"/api/projects/demo/agents/extractor/runs/{run_id}/resume")
    assert response.status_code == 409


async def test_no_run_response_ever_carries_a_key_or_a_base_url(running_app):
    """A run record names the model that ran it (delta A) and nothing else
    about the provider — a project folder is portable and carries no secrets."""
    http, app = running_app
    await http.post("/api/projects/demo/agents/extractor/runs")
    await settle(app)
    body = (await http.get("/api/projects/demo/runs")).text
    assert "api_key" not in body
    assert "base_url" not in body
    assert "http://mock" not in body
```

- [ ] **Step 2: Write `api/runs.py`**

```python
from __future__ import annotations

from fastapi import APIRouter, Depends

from wocai.api.deps import current_author, get_runs, get_store
from wocai.api.objects import MutationResponse, run as apply_command
from wocai.runtime.runs import RunManager
from wocai.store.commands import Author, DeleteRun
from wocai.store.paths import PathError
from wocai.store.runstate import RunState
from wocai.store.store import ProjectStore

router = APIRouter()


class RunView(RunState):
    """A run as the frontend sees it: the on-disk state plus the one derived
    field the canvas needs, so a run can be matched to its agent node without
    the client rebuilding the path convention."""

    agent_path: str


def _view(state: RunState) -> RunView:
    return RunView(**state.model_dump(), agent_path=f"agents/{state.agent}")


@router.post("/projects/{project_id}/agents/{agent}/runs")
async def start_run(
    project_id: str,
    agent: str,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    return _view(await runs.start(project_id, agent, author))


@router.get("/projects/{project_id}/runs")
async def list_project_runs(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
) -> dict:
    live = runs.live_run_ids(project_id)
    return {"runs": [_view(state).model_dump() for state in store.list_runs(project_id, live=live)]}


@router.get("/projects/{project_id}/agents/{agent}/runs")
async def list_agent_runs(
    project_id: str,
    agent: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
) -> dict:
    live = runs.live_run_ids(project_id)
    return {
        "runs": [_view(state).model_dump() for state in store.list_runs(project_id, agent, live=live)]
    }


@router.get("/projects/{project_id}/agents/{agent}/runs/{run_id}")
async def read_run(
    project_id: str,
    agent: str,
    run_id: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
) -> RunView:
    return _view(store.read_run(project_id, agent, run_id, live=runs.live_run_ids(project_id)))


@router.post("/projects/{project_id}/agents/{agent}/runs/{run_id}/resume")
async def resume_run(
    project_id: str,
    agent: str,
    run_id: str,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    return _view(await runs.resume(project_id, agent, run_id, author))


@router.post("/projects/{project_id}/agents/{agent}/runs/{run_id}/cancel")
async def cancel_run(
    project_id: str,
    agent: str,
    run_id: str,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    return _view(await runs.cancel(project_id, agent, run_id))


@router.delete("/projects/{project_id}/agents/{agent}/runs/{run_id}")
async def delete_run(
    project_id: str,
    agent: str,
    run_id: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> MutationResponse:
    if run_id in runs.live_run_ids(project_id):
        raise PathError(
            "run_in_progress",
            f"Run {run_id} is still running — cancel it before deleting it.",
        )
    cmd = DeleteRun(project=project_id, agent=agent, run_id=run_id)
    return await apply_command(store, cmd, author, project_id)
```

- [ ] **Step 3: Build the runtime in `create_app` and stream its events**

```python
def create_app(model_manager: ModelManager | None = None) -> FastAPI:
    ...
    executor = ScriptExecutor(
        timeout_s=config.app_settings().defaults.script_timeout_s,
        memory_cap_mb=config.app_settings().defaults.script_memory_cap_mb,
        output_cap_bytes=config.app_settings().defaults.script_output_cap_bytes,
    )

    async def on_run_change(project_id: str, state) -> None:
        await hub.broadcast(
            project_id,
            "run.changed",
            {**state.model_dump(), "agent_path": f"agents/{state.agent}"},
            {"kind": "agent_run", "id": state.run_id},
        )

    runs = RunManager(
        store=store, config=config, models=models, executor=executor, emit=on_run_change
    )
    app.state.runs = runs
```

The payload is the whole `RunView`, not a delta, for the same reason
`canvas.changed` carries the whole project: the server is authoritative and a
client that reconnects mid-run must be able to replace rather than reconcile
(SPEC §12).

In `api/deps.py`:

```python
def get_runs(request: Request) -> RunManager:
    return request.app.state.runs
```

In `api/__init__.py`, include the runs router.

- [ ] **Step 4: Update the route-count guard**

`MUTATING_ROUTE_COUNT = 29` (Task 4's 25 plus start, resume, cancel and
delete), and add `runs` to the introspected module list in `test_api.py`.

- [ ] **Step 5: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_run_api.py tests/test_api.py -v`
Expected: PASS.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---

## Task 13: Live-run guards and run events over the socket

Delivers the rest of TASK-024. A run holds folder names for minutes at a time;
renaming or deleting those folders underneath it produces a run whose report
names paths that no longer exist. This task refuses those edits while a run is
live, and proves run progress actually reaches a WebSocket client.

**Read before starting:** delta K.

**Files:**
- Modify: `backend/wocai/api/objects.py`, `backend/wocai/api/projects.py`
- Test: `backend/tests/test_live_run_guards.py`

**Interfaces:**
- Produces: `api.objects.assert_no_live_run(runs, project, agent=None)`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_live_run_guards.py`. Reuse the `running_app` fixture shape
from `test_run_api.py`, but script a model that blocks until released so a run
is genuinely live for the duration of the test:

```python
import asyncio
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import finish
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry


class Blocking:
    """A model that holds the first call open until released, so the run under
    test is genuinely mid-stage rather than racing to finish."""

    label = "blocking"

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def complete(self, messages, tools):
        self.started.set()
        await self.release.wait()
        return finish([], "done")


class OneModel(ModelManager):
    def __init__(self, config, adapter):
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
async def live(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://m", model="f", api_key="k"))
    blocking = Blocking()
    app = create_app(model_manager=OneModel(config, blocking))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        await http.post("/api/projects/demo/agents/extractor/stages", json={"name": "extract"})
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
        )
        await http.post("/api/projects/demo/agents/extractor/runs")
        await asyncio.wait_for(blocking.started.wait(), timeout=5)
        yield http, app, blocking
        blocking.release.set()
        await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/projects/demo/agents/extractor", None),
        ("PATCH", "/api/projects/demo/agents/extractor", {"name": "renamed"}),
        ("POST", "/api/projects/demo/agents/extractor/stages", {"name": "late"}),
        ("PATCH", "/api/projects/demo/agents/extractor/stages/10-extract", {"name": "renamed"}),
        ("DELETE", "/api/projects/demo/agents/extractor/stages/10-extract", None),
        ("POST", "/api/projects/demo/agents/extractor/stages/reorder", {"order": ["10-extract"]}),
        ("DELETE", "/api/projects/demo", None),
        ("PATCH", "/api/projects/demo", {"name": "renamed"}),
    ],
)
async def test_structural_edits_are_refused_while_a_run_is_live(live, method, path, body):
    http, _, _ = live
    response = await http.request(method, path, json=body)
    assert response.status_code == 409, f"{method} {path} was allowed mid-run"
    assert response.json()["error"]["code"] == "run_in_progress"


async def test_editing_a_file_is_still_allowed_while_a_run_is_live(live):
    """Only STRUCTURE is frozen. SPEC §6's repair flow has the Assistant fixing
    rules and scripts, and a user may fix a typo in a soul while a run is going;
    neither moves a folder out from under the run."""
    http, _, _ = live
    response = await http.put(
        "/api/projects/demo/file",
        params={"path": "agents/extractor/soul.md"},
        json={"text": "# edited mid-run"},
    )
    assert response.status_code == 200


async def test_another_agent_is_unaffected_by_this_agents_run(live):
    http, _, _ = live
    created = await http.post(
        "/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}}
    )
    assert created.status_code == 200
    assert (await http.delete("/api/projects/demo/agents/other")).status_code == 200


async def test_run_progress_reaches_a_websocket_subscriber(live):
    """The run monitor is fed by these events, so "progress is streamed" has to
    be proved against the real hub rather than assumed from the emit callback."""
    http, app, blocking = live
    queue = app.state.hub.subscribe("demo")
    blocking.release.set()
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    run_events = [event for event in events if event["type"] == "run.changed"]
    assert run_events, "no run.changed event reached the hub"
    assert run_events[-1]["payload"]["status"] == "finished"
    assert run_events[-1]["payload"]["agent_path"] == "agents/extractor"
```

- [ ] **Step 2: Write the guard and apply it**

In `api/objects.py`:

```python
def assert_no_live_run(runs: RunManager, project_id: str, agent: str | None = None) -> None:
    """Refuse a structural edit while a run holds these folder names.

    A run resolves stage folders at start and writes into
    `agents/<a>/runs/<id>/` for minutes. Renaming the agent, renumbering its
    stages or deleting the project mid-run leaves a run whose report names
    paths that no longer exist — and a report that names the wrong path is
    worse than no report.

    Deliberately at the route layer, not in the store: the store knows nothing
    about runs, and Phase 3's Assistant drives these same routes, so it is
    covered by the same check rather than needing its own.
    """
    if agent is not None:
        live = runs.active_run_for(project_id, agent)
    else:
        live = next(iter(runs.live_run_ids(project_id)), None)
    if live:
        raise PathError(
            "run_in_progress",
            f"Run {live} is in progress. Wait for it to finish or cancel it before "
            "renaming, reordering or deleting anything it is using.",
        )
```

Add `runs: RunManager = Depends(get_runs)` and one `assert_no_live_run(...)`
call to: `rename_agent`, `delete_agent`, `create_stage`, `rename_stage`,
`reorder_stages`, `delete_stage` (all with the agent named), and in
`api/projects.py` to `rename_project` and `delete_project` (project-wide, any
agent). `create_agent` and every file route stay unguarded — neither moves a
folder a live run is using.

- [ ] **Step 3: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_live_run_guards.py -v`
Expected: PASS.

- [ ] **Step 4: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`

---
## Task 14: Settings screen — model registry and app defaults

The UI half of TASK-014 and TASK-016, and the screen SPEC §14 makes the first
thing a new user meets: configure one model, test it, pick the Assistant's
model. One invariant runs through every line of it — **the key is write-only.**
The server never returns a key, in any form, not even a last-4 hint; the UI
knows only `key_set` and `key_file`. The form therefore shows an empty
password field on edit, and an untouched field must send **no `api_key` member
at all**, because an empty string would overwrite a working key with nothing.
That rule is the one piece of pure logic here, so it lives in its own module
(`settings/modelForm.ts`) with a vitest file, matching the precedent
`canvas/edgeRules.ts` + `edgeRules.test.ts` already set: the suite tests stores
and pure functions, never React rendering (no React Testing Library is
installed and this plan adds none), and the visual parts are hand-verified.

**Files:**
- Create: `frontend/src/api/runTypes.ts`,
  `frontend/src/settings/modelForm.ts`,
  `frontend/src/settings/ModelForm.tsx`,
  `frontend/src/settings/Settings.tsx`
- Modify: `frontend/src/api/client.ts`, `frontend/src/App.tsx`,
  `frontend/src/app.css`
- Test: `frontend/src/settings/modelForm.test.ts`

**Interfaces:**
- Consumes: the config routes `GET|POST /api/config/models`,
  `PATCH|DELETE /api/config/models/{label}`,
  `POST /api/config/models/{label}/test`, `GET|PUT /api/config/app`; the
  existing `api` client object, `ApiFailure`, `TRANSPORT_ERROR` from
  `api/client.ts`; `ProjectPicker`.
- Produces:
  - `frontend/src/api/runTypes.ts`: `ModelView`, `ModelPayload`, `Defaults`,
    `AppSettings`, `Usage`, `StageStatus`, `RunStatus`, `StageState`,
    `RunView`, `AgentSettingsView`, `TestConnectionResult`
  - `frontend/src/settings/modelForm.ts`: `KeySource`, `ModelDraft`,
    `EMPTY_DRAFT`, `draftFromView(view: ModelView) => ModelDraft`,
    `toModelPayload(draft: ModelDraft) => ModelPayload`,
    `draftProblem(draft: ModelDraft, mode: 'create' | 'edit') => string | null`
  - `<ModelForm mode initial onSubmit onCancel>`, `<Settings onClose>`
  - `api.listModels`, `api.createModel`, `api.updateModel`, `api.deleteModel`,
    `api.testModel`, `api.getAppSettings`, `api.saveAppSettings`
  - `ApiFailure.detail: string | null`

- [ ] **Step 1: Write the wire types**

`frontend/src/api/runTypes.ts` — the Phase 2 half of the wire format, kept
beside `types.ts` rather than inside it because none of it is canvas state:

```ts
/**
 * Phase 2 wire types: the model registry, app settings, and runs.
 *
 * `ModelView` is the ONLY shape a model ever takes on this side of the wire,
 * and it carries no key and no fragment of one (SPEC §8: keys are "never sent
 * to the frontend"). `key_set` says a key is stored; `key_file` names a file
 * in the config folder. Neither is a secret. There is deliberately no
 * `key_hint`, no masked string, no last-4 — a value the UI never receives is
 * a value the UI can never leak.
 */
export interface ModelView {
  label: string
  base_url: string
  model: string
  key_set: boolean
  key_file: string | null
  temperature: number
  max_tokens: number
}

/**
 * The POST/PATCH body for a model entry. `api_key` and `api_key_file` are
 * optional on purpose: on a PATCH, an ABSENT `api_key` means "keep the stored
 * key". `toModelPayload` is the only place that decides whether to include
 * them — see the comment there.
 */
export interface ModelPayload {
  label: string
  base_url: string
  model: string
  api_key?: string
  api_key_file?: string
  temperature?: number
  max_tokens?: number
}

export interface Defaults {
  stage_token_budget: number
  max_iterations: number
  script_timeout_s: number
  script_memory_cap_mb: number
  script_output_cap_bytes: number
}

export interface AppSettings {
  version: number
  assistant_model: string | null
  host_projects_path: string | null
  defaults: Defaults
}

export interface Usage {
  prompt_tokens: number
  completion_tokens: number
}

export type StageStatus = 'pending' | 'running' | 'finished' | 'failed' | 'skipped' | 'cancelled'
export type RunStatus = 'pending' | 'running' | 'finished' | 'failed' | 'cancelled' | 'interrupted'

export interface StageState {
  folder: string
  status: StageStatus
  attempts: number
  started_at: string | null
  finished_at: string | null
  iterations: number
  usage: Usage
  /** False when the provider reported no usage. The UI must then say
   *  "unknown", never 0 — see `spendLabel` in the run store. */
  usage_known: boolean
  outputs: string[]
  reason: string | null
}

export interface RunView {
  run_id: string
  project: string
  /** The agent's folder slug, e.g. "extractor" — what the run routes take. */
  agent: string
  /** "agents/extractor" — matches an agent `NodeView.path`, which is how the
   *  canvas and the inspector find an agent's runs without a second lookup. */
  agent_path: string
  status: RunStatus
  created_at: string
  finished_at: string | null
  resumed_at: string | null
  model: { label: string; name: string }
  inputs: string[]
  upstream: string[]
  stages: StageState[]
  usage: Usage
  usage_known: boolean
  /** The failure cause: the agent's `fail_stage` message, a budget breach, or
   *  an infrastructure error (SPEC §5). This string is what a red node shows. */
  reason: string | null
}

export interface AgentSettingsView {
  model: string | null
  budgets: { stage_token_budget: number | null; max_iterations: number | null }
}

export interface TestConnectionResult {
  ok: boolean
  latency_ms: number
  model: string
  sample: string
}
```

- [ ] **Step 2: Teach `ApiFailure` to carry the envelope's `detail`**

In `frontend/src/api/client.ts`, replace the `ApiFailure` class and
`toFailure` with:

```ts
export class ApiFailure extends Error {
  readonly code: string

  /**
   * The error envelope's third field. Carried because exactly one flow needs
   * it verbatim: a 409 `model_in_use` names the agents still referencing the
   * model, and the settings screen has to show that list before it can offer
   * a replacement (SPEC §8). Null for every failure the server does not
   * detail, and for transport failures, which have no envelope at all.
   */
  readonly detail: string | null

  // Written out longhand rather than as a TypeScript parameter property:
  // parameter properties emit runtime code, which the Vite scaffold's
  // `erasableSyntaxOnly` default forbids. Keeping the scaffold's defaults
  // intact matters more than saving three lines here.
  constructor(code: string, message: string, detail: string | null = null) {
    super(message)
    this.code = code
    this.detail = detail
  }
}
```

```ts
function toFailure(body: unknown, response: Response): ApiFailure {
  const envelope = (
    body as { error?: { code?: string; message?: string; detail?: string | null } } | null
  )?.error
  if (envelope?.code && envelope?.message) {
    return new ApiFailure(envelope.code, envelope.message, envelope.detail ?? null)
  }
  return new ApiFailure(TRANSPORT_ERROR, `${response.status} ${response.statusText}`)
}
```

The existing `client.test.ts` keeps passing unchanged: it asserts with
`toMatchObject` and `instanceof`, neither of which is disturbed by a new
readonly field.

- [ ] **Step 3: Add the config calls to the client**

In `frontend/src/api/client.ts`, extend the type import and add seven entries
to the `api` object, after `deleteProject`:

```ts
import type {
  AppSettings,
  ModelPayload,
  ModelView,
  TestConnectionResult,
} from './runTypes'
```

```ts
  listModels: () => request<{ models: ModelView[] }>('/api/config/models'),
  createModel: (payload: ModelPayload) => request<ModelView>('/api/config/models', json(payload)),
  updateModel: (label: string, payload: ModelPayload) =>
    request<ModelView>(`/api/config/models/${encodeURIComponent(label)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  // `replacement` is what SPEC §8's "deleting a model in use prompts for a
  // replacement" resolves to: the same DELETE, retried once the user has
  // chosen which model the affected agents get instead.
  deleteModel: (label: string, replacement?: string) =>
    request<void>(
      `/api/config/models/${encodeURIComponent(label)}` +
        (replacement ? `?replacement=${encodeURIComponent(replacement)}` : ''),
      { method: 'DELETE' },
    ),
  testModel: (label: string) =>
    request<TestConnectionResult>(`/api/config/models/${encodeURIComponent(label)}/test`, {
      method: 'POST',
    }),
  getAppSettings: () => request<AppSettings>('/api/config/app'),
  saveAppSettings: (settings: AppSettings) =>
    request<AppSettings>('/api/config/app', { method: 'PUT', body: JSON.stringify(settings) }),
```

- [ ] **Step 4: Write the failing form-logic tests**

`frontend/src/settings/modelForm.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { EMPTY_DRAFT, draftFromView, draftProblem, toModelPayload } from './modelForm'
import type { ModelDraft } from './modelForm'
import type { ModelView } from '../api/runTypes'

const STORED: ModelView = {
  label: 'glm',
  base_url: 'https://api.z.ai/api/paas/v4',
  model: 'GLM-5.3-Flash',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
}

const draft = (overrides: Partial<ModelDraft> = {}): ModelDraft => ({
  ...EMPTY_DRAFT,
  label: 'glm',
  base_url: 'https://api.z.ai/api/paas/v4',
  model: 'GLM-5.3-Flash',
  ...overrides,
})

describe('toModelPayload', () => {
  it('sends a typed key', () => {
    const payload = toModelPayload(draft({ key: 'sk-typed-value' }))
    expect(payload.api_key).toBe('sk-typed-value')
    expect(payload).toMatchObject({
      label: 'glm',
      base_url: 'https://api.z.ai/api/paas/v4',
      model: 'GLM-5.3-Flash',
    })
  })

  it('sends NO api_key member when the key field was not touched', () => {
    // The whole point of this module. An empty string would overwrite a
    // working key with nothing; an absent member tells the server to keep the
    // key it already stores.
    const payload = toModelPayload(draft({ key: '' }))
    expect('api_key' in payload).toBe(false)
    expect(JSON.stringify(payload)).not.toContain('api_key')
  })

  it('treats a whitespace-only key field as untouched', () => {
    expect('api_key' in toModelPayload(draft({ key: '   ' }))).toBe(false)
  })

  it('trims the key it does send, so a pasted trailing newline cannot break auth', () => {
    expect(toModelPayload(draft({ key: '  sk-pasted\n' })).api_key).toBe('sk-pasted')
  })

  it('sends the key file name instead of a key when the source is a file', () => {
    const payload = toModelPayload(draft({ keySource: 'file', keyFile: 'zai.key' }))
    expect(payload.api_key_file).toBe('zai.key')
    expect('api_key' in payload).toBe(false)
  })

  it('omits both key members when a file-backed entry names no file', () => {
    const payload = toModelPayload(draft({ keySource: 'file', keyFile: '' }))
    expect('api_key' in payload).toBe(false)
    expect('api_key_file' in payload).toBe(false)
  })

  it('omits blank sampling fields so the server keeps its own defaults', () => {
    const payload = toModelPayload(draft({ temperature: '', maxTokens: '' }))
    expect('temperature' in payload).toBe(false)
    expect('max_tokens' in payload).toBe(false)
  })

  it('sends sampling fields as numbers, not strings', () => {
    const payload = toModelPayload(draft({ temperature: '0.2', maxTokens: '4096' }))
    expect(payload.temperature).toBe(0.2)
    expect(payload.max_tokens).toBe(4096)
  })

  it('trims the label, base url and model name', () => {
    const payload = toModelPayload(draft({ label: ' glm ', base_url: ' http://x/v1 ', model: ' m ' }))
    expect(payload).toMatchObject({ label: 'glm', base_url: 'http://x/v1', model: 'm' })
  })
})

describe('draftFromView', () => {
  it('never carries a key, because the server never sent one', () => {
    expect(draftFromView(STORED).key).toBe('')
  })

  it('round-trips the key file name, which is not a secret', () => {
    const fileBacked = { ...STORED, key_file: 'zai.key' }
    const result = draftFromView(fileBacked)
    expect(result.keySource).toBe('file')
    expect(result.keyFile).toBe('zai.key')
  })

  it('round-trips the sampling settings as editable strings', () => {
    expect(draftFromView(STORED)).toMatchObject({ temperature: '0.2', maxTokens: '4096' })
  })

  it('produces a payload that keeps the stored key when nothing is edited', () => {
    expect('api_key' in toModelPayload(draftFromView(STORED))).toBe(false)
  })
})

describe('draftProblem', () => {
  it('accepts a complete new entry', () => {
    expect(draftProblem(draft({ key: 'sk-x' }), 'create')).toBeNull()
  })

  it('requires a key source on a new entry', () => {
    expect(draftProblem(draft(), 'create')).toMatch(/key/i)
  })

  it('does not require a key when editing — blank means keep the stored one', () => {
    expect(draftProblem(draft(), 'edit')).toBeNull()
  })

  it.each(['label', 'base_url', 'model'] as const)('requires %s', (field) => {
    expect(draftProblem(draft({ [field]: '', key: 'sk-x' }), 'create')).not.toBeNull()
  })

  it('rejects sampling values that are not numbers', () => {
    expect(draftProblem(draft({ key: 'sk-x', temperature: 'warm' }), 'create')).toMatch(/Temperature/)
    expect(draftProblem(draft({ key: 'sk-x', maxTokens: '2.5' }), 'create')).toMatch(/whole number/)
  })
})
```

- [ ] **Step 5: Run the tests to verify they fail**

Run: `cd frontend && npm test`
Expected: FAIL — cannot resolve `./modelForm`

- [ ] **Step 6: Write the form logic**

`frontend/src/settings/modelForm.ts`:

```ts
import type { ModelPayload, ModelView } from '../api/runTypes'

/** Where a model entry's key comes from: typed inline, or a file in the config folder. */
export type KeySource = 'inline' | 'file'

export interface ModelDraft {
  label: string
  base_url: string
  model: string
  keySource: KeySource
  /**
   * ALWAYS starts empty, including when editing an existing entry: the server
   * never returns a key, in any form. An empty field therefore cannot mean
   * "the key is blank" — it means "leave the stored key alone", and
   * `toModelPayload` encodes that by omitting `api_key` entirely.
   */
  key: string
  keyFile: string
  /** Sampling settings are strings while editing so that "blank" stays
   *  distinguishable from 0 — blank means "let the server decide". */
  temperature: string
  maxTokens: string
}

export const EMPTY_DRAFT: ModelDraft = {
  label: '',
  base_url: '',
  model: '',
  keySource: 'inline',
  key: '',
  keyFile: '',
  temperature: '',
  maxTokens: '',
}

export function draftFromView(view: ModelView): ModelDraft {
  return {
    label: view.label,
    base_url: view.base_url,
    model: view.model,
    keySource: view.key_file ? 'file' : 'inline',
    // Not `view.key`: there is no such field, by design.
    key: '',
    // The file NAME is not a secret — the server returns it in `key_file` —
    // so it round-trips. The key itself never can, which is why `key` above
    // does not.
    keyFile: view.key_file ?? '',
    temperature: String(view.temperature),
    maxTokens: String(view.max_tokens),
  }
}

export function toModelPayload(draft: ModelDraft): ModelPayload {
  const payload: ModelPayload = {
    label: draft.label.trim(),
    base_url: draft.base_url.trim(),
    model: draft.model.trim(),
  }

  // The write-only key rule, in one place:
  //   inline + something typed -> send it (trimmed: a pasted key often drags
  //                               a trailing newline that breaks auth)
  //   inline + nothing typed   -> send NO api_key member at all, so a PATCH
  //                               keeps the key already stored
  //   file                     -> send the file name, which is not a secret
  // Sending `api_key: ''` instead of omitting it would silently destroy a
  // working key every time a user edited a temperature. That is the bug this
  // function exists to make impossible.
  if (draft.keySource === 'inline') {
    const typed = draft.key.trim()
    if (typed) payload.api_key = typed
  } else {
    const file = draft.keyFile.trim()
    if (file) payload.api_key_file = file
  }

  const temperature = Number(draft.temperature.trim())
  if (draft.temperature.trim() !== '' && Number.isFinite(temperature)) {
    payload.temperature = temperature
  }
  const maxTokens = Number(draft.maxTokens.trim())
  if (draft.maxTokens.trim() !== '' && Number.isInteger(maxTokens)) {
    payload.max_tokens = maxTokens
  }
  return payload
}

export function draftProblem(draft: ModelDraft, mode: 'create' | 'edit'): string | null {
  if (!draft.label.trim()) return 'A label is required — agents reference a model by its label.'
  if (!draft.base_url.trim()) return 'A base URL is required (the OpenAI-compatible endpoint root).'
  if (!draft.model.trim()) return 'A model name is required.'
  // Only on create: an edit with a blank key field is the normal case, and it
  // means "keep the stored key".
  if (mode === 'create') {
    const hasKey = draft.keySource === 'inline' ? draft.key.trim() !== '' : draft.keyFile.trim() !== ''
    if (!hasKey) return 'A new model needs a key: paste one, or name a key file in the config folder.'
  }
  if (draft.temperature.trim() !== '' && !Number.isFinite(Number(draft.temperature.trim()))) {
    return 'Temperature must be a number.'
  }
  if (draft.maxTokens.trim() !== '' && !Number.isInteger(Number(draft.maxTokens.trim()))) {
    return 'Max tokens must be a whole number.'
  }
  return null
}
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `cd frontend && npm test`
Expected: all PASS

- [ ] **Step 8: Write the model form component**

`frontend/src/settings/ModelForm.tsx`:

**Correction found during implementation (2026-09-03).** This file and
`modelForm.ts` differ only in casing, and extensionless resolution tries `.ts`
before `.tsx`. On a case-insensitive filesystem — Windows here, and macOS —
`import { ModelForm } from './ModelForm'` resolves to the *logic* module and
`tsc -b` fails with TS2305 and TS1261. The plan is only correct on a
case-sensitive filesystem. The fix keeps both filenames and disambiguates the
one import site with an explicit extension, which `allowImportingTsExtensions`
already permits:

```ts
import { ModelForm } from './ModelForm.tsx'
```


```tsx
import { useState, type FormEvent } from 'react'

import type { ModelPayload, ModelView } from '../api/runTypes'
import { EMPTY_DRAFT, draftFromView, draftProblem, toModelPayload, type ModelDraft } from './modelForm'

export function ModelForm({
  mode,
  initial,
  onSubmit,
  onCancel,
}: {
  mode: 'create' | 'edit'
  initial: ModelView | null
  onSubmit: (payload: ModelPayload) => Promise<void>
  onCancel: () => void
}) {
  const [draft, setDraft] = useState<ModelDraft>(initial ? draftFromView(initial) : EMPTY_DRAFT)
  const [busy, setBusy] = useState(false)
  const set = (patch: Partial<ModelDraft>) => setDraft({ ...draft, ...patch })
  const problem = draftProblem(draft, mode)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (problem) return
    setBusy(true)
    try {
      await onSubmit(toModelPayload(draft))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="model-form" onSubmit={submit}>
      <label className="settings-field">
        <span>Label</span>
        <input
          value={draft.label}
          onChange={(event) => set({ label: event.target.value })}
          // Agents reference a model by its label (SPEC §8). Renaming one
          // would strand every agent.json pointing at the old name, so v1
          // edits everything except the label; to rename, add and reassign.
          readOnly={mode === 'edit'}
          autoFocus={mode === 'create'}
        />
      </label>

      <label className="settings-field">
        <span>Base URL</span>
        <input
          value={draft.base_url}
          onChange={(event) => set({ base_url: event.target.value })}
          placeholder="https://api.z.ai/api/paas/v4"
        />
      </label>

      <label className="settings-field">
        <span>Model name</span>
        <input
          value={draft.model}
          onChange={(event) => set({ model: event.target.value })}
          placeholder="GLM-5.3-Flash"
        />
      </label>

      <fieldset className="settings-keys">
        <legend>API key</legend>
        <label className="settings-radio">
          <input
            type="radio"
            name={`key-source-${mode}-${initial?.label ?? 'new'}`}
            checked={draft.keySource === 'inline'}
            onChange={() => set({ keySource: 'inline' })}
          />
          <span>Paste a key</span>
        </label>
        <label className="settings-radio">
          <input
            type="radio"
            name={`key-source-${mode}-${initial?.label ?? 'new'}`}
            checked={draft.keySource === 'file'}
            onChange={() => set({ keySource: 'file' })}
          />
          <span>Read it from a file in the config folder</span>
        </label>

        {draft.keySource === 'inline' ? (
          <label className="settings-field">
            <span>Key</span>
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={draft.key}
              onChange={(event) => set({ key: event.target.value })}
              placeholder={
                mode === 'edit'
                  ? 'Leave blank to keep the stored key'
                  : 'Paste the API key — it is stored in the config folder, never in a project'
              }
            />
          </label>
        ) : (
          <label className="settings-field">
            <span>Key file</span>
            <input
              value={draft.keyFile}
              onChange={(event) => set({ keyFile: event.target.value })}
              placeholder="zai.key"
            />
          </label>
        )}

        <p className="settings-hint">
          {/* Said out loud, because a blank password field is otherwise
              ambiguous and a user who assumes "blank = no key" will retype a
              secret they did not need to handle. */}
          The key is write-only: the server stores it and never sends it back,
          not even a masked hint. This field is empty every time you open it.
          {mode === 'edit' ? ' Leave it blank and the stored key is untouched.' : ''}
        </p>
      </fieldset>

      <div className="model-form-row">
        <label className="settings-field">
          <span>Temperature</span>
          <input
            value={draft.temperature}
            onChange={(event) => set({ temperature: event.target.value })}
            placeholder="server default"
          />
        </label>
        <label className="settings-field">
          <span>Max tokens</span>
          <input
            value={draft.maxTokens}
            onChange={(event) => set({ maxTokens: event.target.value })}
            placeholder="server default"
          />
        </label>
      </div>

      {problem && <p className="settings-problem">{problem}</p>}

      <div className="model-form-actions">
        <button type="submit" disabled={problem !== null || busy}>
          {mode === 'create' ? 'Add model' : 'Save changes'}
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}
```

- [ ] **Step 9: Write the settings screen**

`frontend/src/settings/Settings.tsx`:

```tsx
import { useCallback, useEffect, useState } from 'react'

import { ApiFailure, api } from '../api/client'
import type { AppSettings, Defaults, ModelPayload, ModelView } from '../api/runTypes'
import { ModelForm } from './ModelForm'

const NEW_MODEL = '\u0000new'

const DEFAULT_FIELDS: { key: keyof Defaults; label: string; hint: string }[] = [
  {
    key: 'stage_token_budget',
    label: 'Stage token budget',
    hint: 'Prompt + completion tokens one stage may spend before the run stops.',
  },
  {
    key: 'max_iterations',
    label: 'Max loop iterations',
    hint: 'How many model calls one stage may make before the run stops.',
  },
  { key: 'script_timeout_s', label: 'Script timeout (s)', hint: 'Per script run.' },
  { key: 'script_memory_cap_mb', label: 'Script memory cap (MB)', hint: 'Per script run.' },
  {
    key: 'script_output_cap_bytes',
    label: 'Script output cap (bytes)',
    hint: 'How much stdout/stderr comes back to the loop.',
  },
]

function errorMessage(failure: unknown): string {
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

/** A delete the server refused with 409 `model_in_use`, awaiting a replacement. */
interface InUse {
  label: string
  detail: string
  replacement: string
}

export function Settings({ onClose }: { onClose: () => void }) {
  const [models, setModels] = useState<ModelView[]>([])
  const [app, setApp] = useState<AppSettings | null>(null)
  const [appDraft, setAppDraft] = useState<AppSettings | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [tests, setTests] = useState<Record<string, string>>({})
  const [inUse, setInUse] = useState<InUse | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadModels = useCallback(
    () => api.listModels().then((result) => setModels(result.models)),
    [],
  )

  useEffect(() => {
    // The app section is loaded once and edited as a draft, so a model
    // mutation (which reloads only the model list) never discards a host path
    // the user is halfway through typing.
    Promise.all([loadModels(), api.getAppSettings()])
      .then(([, settings]) => {
        setApp(settings)
        setAppDraft(settings)
      })
      .catch((failure) => setError(errorMessage(failure)))
  }, [loadModels])

  const submitModel = async (payload: ModelPayload) => {
    setError(null)
    try {
      if (editing === NEW_MODEL) await api.createModel(payload)
      else if (editing) await api.updateModel(editing, payload)
      setEditing(null)
      await loadModels()
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }

  const test = async (label: string) => {
    setTests((current) => ({ ...current, [label]: 'testing…' }))
    try {
      const result = await api.testModel(label)
      setTests((current) => ({
        ...current,
        [label]: `ok — ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`,
      }))
    } catch (failure) {
      // The server's message verbatim. An auth failure or a wrong base URL is
      // the entire reason this button exists; paraphrasing it hides the cause
      // the user needs to act on (SPEC §12).
      setTests((current) => ({ ...current, [label]: errorMessage(failure) }))
    }
  }

  const remove = async (label: string, replacement?: string) => {
    setError(null)
    try {
      await api.deleteModel(label, replacement)
      setInUse(null)
      await loadModels()
    } catch (failure) {
      if (failure instanceof ApiFailure && failure.code === 'model_in_use') {
        // SPEC §8: "deleting a model in use prompts for a replacement". The
        // server already named the agents in `detail` — show that list rather
        // than a generic refusal, then retry the same DELETE with
        // ?replacement=<label>.
        setInUse({ label, detail: failure.detail ?? failure.message, replacement: '' })
        return
      }
      setError(errorMessage(failure))
    }
  }

  const saveApp = async () => {
    if (!appDraft) return
    setError(null)
    try {
      const saved = await api.saveAppSettings(appDraft)
      // Both copies come from the response, not from the draft: the server is
      // authoritative, and it may normalize what it was sent.
      setApp(saved)
      setAppDraft(saved)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }

  const appDirty = app !== null && appDraft !== null && JSON.stringify(app) !== JSON.stringify(appDraft)

  return (
    <div className="settings">
      <header className="settings-header">
        <button type="button" onClick={onClose}>
          ← Back
        </button>
        <h1>Settings</h1>
      </header>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <section className="settings-section">
        <h2>Models</h2>
        <p className="settings-hint">
          Keys live in the app's config folder, never inside a project, and are never sent back to
          this screen (SPEC §8). A project folder you zip and carry between machines contains no
          secret.
        </p>

        <ul className="settings-list">
          {models.length === 0 && <li className="settings-empty">No models configured yet.</li>}
          {models.map((model) => (
            <li key={model.label} className="model-row">
              <div className="model-row-main">
                <span className="model-row-label">{model.label}</span>
                <code className="model-row-detail">
                  {model.model} · {model.base_url}
                </code>
                <span className="model-row-key">
                  {model.key_file
                    ? `key file: ${model.key_file}`
                    : model.key_set
                      ? 'key stored'
                      : 'no key'}
                </span>
              </div>
              <div className="model-row-actions">
                <button type="button" onClick={() => void test(model.label)}>
                  Test connection
                </button>
                <button type="button" onClick={() => setEditing(model.label)}>
                  Edit
                </button>
                <button type="button" onClick={() => void remove(model.label)}>
                  Delete
                </button>
              </div>
              {tests[model.label] && (
                <div className="test-result" aria-live="polite">
                  {tests[model.label]}
                </div>
              )}
              {editing === model.label && (
                <ModelForm
                  mode="edit"
                  initial={model}
                  onSubmit={submitModel}
                  onCancel={() => setEditing(null)}
                />
              )}
              {inUse?.label === model.label && (
                <div className="settings-inuse" role="alert">
                  <p>{inUse.detail}</p>
                  <label className="settings-field">
                    <span>Give those agents this model instead</span>
                    <select
                      value={inUse.replacement}
                      onChange={(event) => setInUse({ ...inUse, replacement: event.target.value })}
                    >
                      <option value="">Choose a replacement…</option>
                      {models
                        .filter((candidate) => candidate.label !== inUse.label)
                        .map((candidate) => (
                          <option key={candidate.label} value={candidate.label}>
                            {candidate.label}
                          </option>
                        ))}
                    </select>
                  </label>
                  <div className="model-form-actions">
                    <button
                      type="button"
                      disabled={!inUse.replacement}
                      onClick={() => void remove(inUse.label, inUse.replacement)}
                    >
                      Reassign and delete
                    </button>
                    <button type="button" onClick={() => setInUse(null)}>
                      Keep the model
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>

        {editing === NEW_MODEL ? (
          <ModelForm
            mode="create"
            initial={null}
            onSubmit={submitModel}
            onCancel={() => setEditing(null)}
          />
        ) : (
          <button type="button" onClick={() => setEditing(NEW_MODEL)}>
            Add a model
          </button>
        )}
      </section>

      {appDraft && (
        <section className="settings-section">
          <h2>Application</h2>

          <label className="settings-field">
            <span>Assistant model</span>
            <select
              value={appDraft.assistant_model ?? ''}
              onChange={(event) =>
                setAppDraft({ ...appDraft, assistant_model: event.target.value || null })
              }
            >
              <option value="">Not set</option>
              {models.map((model) => (
                <option key={model.label} value={model.label}>
                  {model.label}
                </option>
              ))}
            </select>
          </label>
          {appDraft.assistant_model === null && (
            <p className="settings-hint">
              Choosing the Assistant's model is the one required setup step (SPEC §14). The
              Assistant panel arrives in Phase 3; the setting is stored now.
            </p>
          )}

          <label className="settings-field">
            <span>Host projects path</span>
            <input
              value={appDraft.host_projects_path ?? ''}
              onChange={(event) =>
                setAppDraft({ ...appDraft, host_projects_path: event.target.value || null })
              }
              placeholder="D:\Wocai\projects"
            />
          </label>
          <p className="settings-hint">
            {/* The container sees only /data/projects. This one field is what
                lets the UI turn a container path into a vscode://file/ link
                (SPEC §4). The links themselves are TASK-043, Phase 5. */}
            Where the projects folder lives on this machine. Used only to build "Open in VS Code"
            links.
          </p>

          <h3>Defaults</h3>
          {DEFAULT_FIELDS.map((field) => (
            <label className="settings-field" key={field.key}>
              <span>{field.label}</span>
              <input
                type="number"
                min={1}
                value={appDraft.defaults[field.key]}
                onChange={(event) =>
                  setAppDraft({
                    ...appDraft,
                    defaults: { ...appDraft.defaults, [field.key]: Number(event.target.value) },
                  })
                }
              />
              <small className="settings-hint">{field.hint}</small>
            </label>
          ))}

          <div className="model-form-actions">
            <button type="button" onClick={() => void saveApp()} disabled={!appDirty}>
              Save application settings
            </button>
            {appDirty && <span className="dirty" title="Unsaved changes">●</span>}
          </div>
        </section>
      )}
    </div>
  )
}
```

- [ ] **Step 10: Make Settings reachable from the header and from the project picker**

In `frontend/src/App.tsx`, add the import and one piece of state, and two
reachable entry points. SPEC §14 puts model setup *before* the first project
exists, so the picker needs its own door into this screen.

```tsx
import { Settings } from './settings/Settings'
import type { AppSettings } from './api/runTypes'
```

```tsx
/**
 * The pre-project door into Settings (SPEC §14: configure a model and pick the
 * Assistant's before doing anything else). Also states the one thing a
 * first-run user cannot guess — that nothing is configured yet. A failed fetch
 * says nothing at all: the picker below already reports a backend outage, and
 * two error banners for one cause is noise.
 */
function FirstRunBar({ onOpenSettings }: { onOpenSettings: () => void }) {
  const [settings, setSettings] = useState<AppSettings | null>(null)

  useEffect(() => {
    api.getAppSettings().then(setSettings).catch(() => setSettings(null))
  }, [])

  return (
    <div className="first-run">
      <button type="button" onClick={onOpenSettings}>
        Settings
      </button>
      {settings?.assistant_model === null && (
        <span className="first-run-hint">
          No Assistant model is configured yet — add one in Settings.
        </span>
      )}
    </div>
  )
}
```

Inside `App`, add `const [showSettings, setShowSettings] = useState(false)`
**above** the existing effects, then replace the two return statements:

```tsx
  // Declared after every hook, so opening Settings never unmounts the
  // WebSocket effect above: the socket stays connected and the canvas is
  // exactly where it was when the screen closes.
  if (showSettings) return <Settings onClose={() => setShowSettings(false)} />

  if (!projectId) {
    return (
      <div className="picker-shell">
        <FirstRunBar onOpenSettings={() => setShowSettings(true)} />
        <ProjectPicker onOpen={setProjectId} />
      </div>
    )
  }
```

and add a header button beside the connection badge:

```tsx
        <span className={`conn conn-${connection}`}>{connection}</span>
        <button type="button" onClick={() => setShowSettings(true)}>
          Settings
        </button>
```

- [ ] **Step 11: Style the screen**

Append to `frontend/src/app.css`:

```css
/* Settings screen (SPEC §8, §14) */
.picker-shell {
  height: 100vh;
}

.first-run {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  padding: 10px 16px;
  border-bottom: 1px solid #e5e4e7;
}

.first-run-hint {
  font-size: 13px;
  color: #92400e;
}

.settings {
  max-width: 720px;
  margin: 0 auto;
  padding: 0 16px 48px;
}

.settings-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 0;
}

.settings-header h1 {
  font-size: 20px;
  margin: 0;
}

.settings-section {
  border-top: 1px solid #e5e4e7;
  padding: 16px 0;
}

.settings-section h2 {
  font-size: 15px;
  margin: 0 0 8px;
}

.settings-section h3 {
  font-size: 13px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #6b6d76;
  margin: 20px 0 8px;
}

.settings-hint {
  font-size: 12px;
  color: #6b6d76;
  margin: 4px 0 12px;
}

.settings-problem {
  font-size: 12px;
  color: #991b1b;
  margin: 4px 0;
}

.settings-empty {
  font-size: 13px;
  color: #6b6d76;
  font-style: italic;
}

.settings-list {
  list-style: none;
  margin: 0 0 12px;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.settings-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 12px;
}

.settings-field > span {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #6b6d76;
}

.settings-field input,
.settings-field select {
  padding: 6px 8px;
  font: inherit;
}

.settings-field input[readonly] {
  background: #f4f4f6;
  color: #6b6d76;
}

.settings-radio {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  margin-bottom: 4px;
}

.settings-keys {
  border: 1px solid #e5e4e7;
  border-radius: 6px;
  padding: 10px 12px;
  margin: 0 0 12px;
}

.settings-keys legend {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #6b6d76;
}

.model-row {
  border: 1px solid #d8d7dd;
  border-radius: 6px;
  padding: 10px 12px;
}

.model-row-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.model-row-label {
  font-weight: 600;
}

.model-row-detail,
.model-row-key {
  font-size: 11px;
  color: #6b6d76;
}

.model-row-actions,
.model-form-actions,
.model-form-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}

.model-form-row > .settings-field {
  flex: 1;
}

.model-form {
  border-top: 1px solid #e5e4e7;
  margin-top: 10px;
  padding-top: 10px;
}

.test-result {
  margin-top: 8px;
  font-size: 12px;
  background: #f4f4f6;
  border-radius: 4px;
  padding: 6px 8px;
  word-break: break-word;
}

.settings-inuse {
  margin-top: 10px;
  background: #fef2f2;
  border: 1px solid #fca5a5;
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 13px;
}
```

- [ ] **Step 12: Run the tests and the typecheck**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: all tests PASS, no type errors. (Build mode, never bare
`npx tsc --noEmit` — the root tsconfig has `"files": []` and bare `tsc` checks
nothing.)

- [ ] **Step 13: Verify by hand**

With the backend running (`docker compose -f docker-compose.dev.yml up -d`) and
`npm run dev`:

1. Open `http://localhost:5173` with no project open. Confirm the **Settings**
   button sits above the project list, with the line "No Assistant model is
   configured yet".
2. Click **Settings** → **Add a model**. Fill label `glm`, base URL and model
   name, choose **Read it from a file in the config folder**, enter `zai.key`,
   press **Add model**. Confirm the row appears reading `key file: zai.key`.
3. Press **Test connection**. Confirm the result line shows a latency in ms,
   the model name, and a short sample reply. (This is a real round-trip and is
   the point of the button — it is a manual action, never an automated test.)
4. Press **Edit**. Confirm the **Key file** field shows `zai.key`, then switch
   to **Paste a key** and confirm the key box is **empty** with the placeholder
   "Leave blank to keep the stored key". Change only Temperature to `0.3` and
   save. Press **Edit** again and confirm temperature is `0.3` and the entry
   still reads as keyed — the stored key survived an edit that never touched it.
5. In the browser devtools Network tab, inspect that PATCH's request body.
   Confirm there is **no `api_key` member at all** — not an empty string.
6. Inspect the response of `GET /api/config/models`. Confirm no key, no
   fragment of one, and no `key_hint`-style field anywhere in it.
7. Set **Assistant model** to `glm`, type a **Host projects path**, press
   **Save application settings**, reload the page and confirm both persisted.
8. Add a second model, then delete `glm` while an agent uses it (create one
   first and set its model in Task 15's agent pane if none exists). Confirm the
   red block names the agents, that the replacement `<select>` lists the other
   model, and that **Reassign and delete** removes the entry.
9. Tab through the screen from the top: every control must be reachable and
   operable from the keyboard, and Enter inside the model form submits it.

- [ ] **Step 14: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: both green. No commit — this repository does not use git.

---

## Task 15: Agent settings, the Run button, the run monitor, and running node states

The UI half of TASK-024 plus the button that starts a run. A second Zustand
store holds runs keyed by run id, under exactly the discipline `canvasStore`
already follows: server state verbatim, replace never merge, one high-water
`seq` mark, and a `resync` that clears that mark because a restarted backend
starts numbering at 1 again.

Run state is deliberately **not** mirrored into `canvasStore`. Two stores
authoritative for one fact is how a canvas starts lying, and a `run.changed`
frame arrives on every loop iteration — folding it into the node list would
rebuild `flowNodes` and re-render every node on the canvas for a token count
that concerns one of them. Instead `ObjectNode` selects the single `RunView`
object for its own agent; that reference changes only when that agent's run
changed, so unrelated frames re-render nothing.

Two honesty rules carry through the whole task. A run that reports
`usage_known: false` shows **"unknown"**, never `0` — a spend counter that lies
is the same defect class as a canvas that lies. And the monitor never tails
`run.log`: progress travels as `run.changed` (a complete, typed `RunView`), and
a log is a file you open with an explicit GET.

**Files:**
- Create: `frontend/src/store/runStore.ts`,
  `frontend/src/inspector/AgentSettings.tsx`,
  `frontend/src/runs/RunMonitor.tsx`, `frontend/src/runs/RunReport.tsx`
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/client.ts`,
  `frontend/src/api/ws.ts`, `frontend/src/canvas/nodes/ObjectNode.tsx`,
  `frontend/src/inspector/Inspector.tsx`, `frontend/src/App.tsx`,
  `frontend/src/app.css`
- Test: `frontend/src/store/runStore.test.ts`

**Interfaces:**
- Consumes: `RunView`, `StageState`, `Usage`, `RunStatus`, `StageStatus`,
  `AgentSettingsView`, `ModelView`, `Defaults` from `api/runTypes.ts` (Task 14);
  `api.listModels`, `api.getAppSettings` (Task 14); `useCanvasStore`,
  `api.readFile`, `ApiFailure`; the run routes
  `POST|GET /api/projects/{p}/agents/{agent}/runs`,
  `GET /api/projects/{p}/runs`,
  `GET|DELETE /api/projects/{p}/agents/{agent}/runs/{run_id}`,
  `POST .../runs/{run_id}/resume`, `POST .../runs/{run_id}/cancel`,
  `GET|PATCH /api/projects/{p}/agents/{agent}/settings`.
- Produces:
  - `useRunStore` with `runs: Record<string, RunView>`, `seq`, `resetRuns()`,
    `replaceRuns(runs, seq?)`, `resyncRuns(runs)`, `upsertRun(run)`,
    `applyRunEvent(event)`, `runsForAgent(agentPath)`, `activeRun(agentPath)`
  - pure exports `runsForAgent(runs, agentPath)`, `activeRun(runs, agentPath)`,
    `latestRun(runs, agentPath)`, `spendLabel(usage, usageKnown)`,
    `stageSummary(run)`
  - `<AgentSettings projectId agent onOpenSettings>`,
    `<RunMonitor projectId>`, `<RunReport projectId run>`
  - `api.getAgentSettings`, `api.saveAgentSettings`, `api.startRun`,
    `api.listAgentRuns`, `api.listRuns`, `api.getRun`, `api.resumeRun`,
    `api.cancelRun`, `api.deleteRun`
  - `Inspector` gains a required `onOpenSettings: () => void` prop

- [ ] **Step 1: Widen the WebSocket event union and add the run calls**

In `frontend/src/api/types.ts`:

```ts
export interface WsEvent {
  type: 'canvas.changed' | 'file.changed' | 'project.deleted' | 'run.changed'
  seq: number
  payload: unknown
  author: { kind: string; id: string }
}
```

In `frontend/src/api/client.ts`, extend the `runTypes` import with
`AgentSettingsView` and `RunView`, and add to the `api` object:

```ts
  getAgentSettings: (p: string, agent: string) =>
    request<AgentSettingsView>(`/api/projects/${p}/agents/${agent}/settings`),
  saveAgentSettings: (p: string, agent: string, settings: AgentSettingsView) =>
    request<MutationResponse>(`/api/projects/${p}/agents/${agent}/settings`, {
      method: 'PATCH',
      body: JSON.stringify(settings),
    }),

  startRun: (p: string, agent: string) =>
    request<RunView>(`/api/projects/${p}/agents/${agent}/runs`, { method: 'POST' }),
  listAgentRuns: (p: string, agent: string) =>
    request<{ runs: RunView[] }>(`/api/projects/${p}/agents/${agent}/runs`),
  // Every agent's runs at once: what the monitor shows, and what a reconnect
  // re-reads. One call, because a resync must not fan out over the agent list.
  listRuns: (p: string) => request<{ runs: RunView[] }>(`/api/projects/${p}/runs`),
  getRun: (p: string, agent: string, runId: string) =>
    request<RunView>(`/api/projects/${p}/agents/${agent}/runs/${runId}`),
  resumeRun: (p: string, agent: string, runId: string) =>
    request<RunView>(`/api/projects/${p}/agents/${agent}/runs/${runId}/resume`, { method: 'POST' }),
  cancelRun: (p: string, agent: string, runId: string) =>
    request<RunView>(`/api/projects/${p}/agents/${agent}/runs/${runId}/cancel`, { method: 'POST' }),
  deleteRun: (p: string, agent: string, runId: string) =>
    request<MutationResponse>(`/api/projects/${p}/agents/${agent}/runs/${runId}`, {
      method: 'DELETE',
    }),
```

- [ ] **Step 2: Write the failing run-store tests**

`frontend/src/store/runStore.test.ts`:

```ts
import { beforeEach, describe, expect, it } from 'vitest'

import { latestRun, runsForAgent, spendLabel, stageSummary, useRunStore } from './runStore'
import type { RunView, StageState, StageStatus } from '../api/runTypes'
import type { WsEvent } from '../api/types'

const stage = (folder: string, status: StageStatus = 'pending'): StageState => ({
  folder,
  status,
  attempts: status === 'pending' ? 0 : 1,
  started_at: null,
  finished_at: null,
  iterations: 0,
  usage: { prompt_tokens: 0, completion_tokens: 0 },
  usage_known: true,
  outputs: [],
  reason: null,
})

const run = (overrides: Partial<RunView> & { run_id: string }): RunView => ({
  project: 'demo',
  agent: 'extractor',
  agent_path: 'agents/extractor',
  status: 'running',
  created_at: '2026-09-02T10:00:00Z',
  finished_at: null,
  resumed_at: null,
  model: { label: 'glm', name: 'GLM-5.3-Flash' },
  inputs: [],
  upstream: [],
  stages: [stage('10-extract', 'running'), stage('20-classify')],
  usage: { prompt_tokens: 900, completion_tokens: 100 },
  usage_known: true,
  reason: null,
  ...overrides,
})

const frame = (payload: RunView, seq: number): WsEvent => ({
  type: 'run.changed',
  seq,
  payload,
  author: { kind: 'agent_run', id: payload.run_id },
})

beforeEach(() => useRunStore.getState().resetRuns())

describe('runStore', () => {
  it('takes the server run list verbatim', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' }), run({ run_id: 'r2' })], 1)
    expect(Object.keys(useRunStore.getState().runs).sort()).toEqual(['r1', 'r2'])
    expect(useRunStore.getState().seq).toBe(1)
  })

  it('drops a run the server no longer reports rather than merging it', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' }), run({ run_id: 'r2' })], 1)
    useRunStore.getState().replaceRuns([run({ run_id: 'r2' })], 2)
    expect(Object.keys(useRunStore.getState().runs)).toEqual(['r2'])
  })

  it('replaces the run an event names and leaves the others alone', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' }), run({ run_id: 'r2' })], 1)
    const before = useRunStore.getState().runs.r2
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'finished' }), 2))
    expect(useRunStore.getState().runs.r1.status).toBe('finished')
    expect(useRunStore.getState().runs.r2).toBe(before)
  })

  it('adds a run id it has never seen', () => {
    useRunStore.getState().replaceRuns([], 1)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r9' }), 2))
    expect(useRunStore.getState().runs.r9.run_id).toBe('r9')
  })

  it('ignores an event whose seq is not newer', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 5)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'failed' }), 5))
    expect(useRunStore.getState().runs.r1.status).toBe('running')
  })

  it('applies an event whose seq is newer', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 1)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'failed' }), 2))
    expect(useRunStore.getState().runs.r1.status).toBe('failed')
  })

  it('ignores a frame that is not a run event', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 1)
    useRunStore.getState().applyRunEvent({
      type: 'canvas.changed',
      seq: 2,
      payload: { id: 'demo', canvas: { nodes: [], edges: [] }, unplaced: [] },
      author: { kind: 'user', id: 'local' },
    })
    expect(Object.keys(useRunStore.getState().runs)).toEqual(['r1'])
  })

  it('clears the high-water mark on resync, so a restarted backend is heard', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 40)
    useRunStore.getState().resyncRuns([run({ run_id: 'r1' })])
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'finished' }), 1))
    expect(useRunStore.getState().runs.r1.status).toBe('finished')
  })

  it('upserts a run returned by an HTTP call without disturbing the others', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 1)
    useRunStore.getState().upsertRun(run({ run_id: 'r2', status: 'pending' }))
    expect(Object.keys(useRunStore.getState().runs).sort()).toEqual(['r1', 'r2'])
  })
})

describe('run selectors', () => {
  const runs = {
    old: run({ run_id: 'old', created_at: '2026-09-01T08:00:00Z', status: 'finished' }),
    mid: run({ run_id: 'mid', created_at: '2026-09-02T09:00:00Z', status: 'failed' }),
    other: run({ run_id: 'other', agent_path: 'agents/writer', created_at: '2026-09-03T09:00:00Z' }),
  }

  it('returns only the named agent\u2019s runs, newest first', () => {
    expect(runsForAgent(runs, 'agents/extractor').map((r) => r.run_id)).toEqual(['mid', 'old'])
  })

  it('returns the newest run whatever its status', () => {
    expect(latestRun(runs, 'agents/extractor')?.run_id).toBe('mid')
  })

  it('reports no active run when every run has ended', () => {
    useRunStore.getState().replaceRuns(Object.values(runs), 1)
    expect(useRunStore.getState().activeRun('agents/extractor')).toBeUndefined()
  })

  it.each(['running', 'pending'] as const)('reports a %s run as active', (status) => {
    useRunStore.getState().replaceRuns(
      [...Object.values(runs), run({ run_id: 'live', created_at: '2026-09-04T09:00:00Z', status })],
      1,
    )
    expect(useRunStore.getState().activeRun('agents/extractor')?.run_id).toBe('live')
  })

  it('reads through the store methods the same way as the pure helpers', () => {
    useRunStore.getState().replaceRuns(Object.values(runs), 1)
    expect(useRunStore.getState().runsForAgent('agents/writer').map((r) => r.run_id)).toEqual(['other'])
  })
})

describe('spendLabel', () => {
  it('sums prompt and completion tokens when usage is known', () => {
    expect(spendLabel({ prompt_tokens: 900, completion_tokens: 100 }, true)).toContain('1,000')
  })

  it('says unknown, never 0, when the provider reported no usage', () => {
    const label = spendLabel({ prompt_tokens: 0, completion_tokens: 0 }, false)
    expect(label).toBe('unknown')
    expect(label).not.toContain('0')
  })
})

describe('stageSummary', () => {
  it('names the running stage and how many stages are done', () => {
    expect(stageSummary(run({ run_id: 'r1' }))).toBe('10-extract · 0/2')
  })

  it('names the failed stage once the run has stopped', () => {
    const failed = run({
      run_id: 'r1',
      status: 'failed',
      stages: [stage('10-extract', 'finished'), stage('20-classify', 'failed')],
    })
    expect(stageSummary(failed)).toBe('20-classify · 1/2')
  })

  it('falls back to the run status when no stage is running or failed', () => {
    const done = run({
      run_id: 'r1',
      status: 'finished',
      stages: [stage('10-extract', 'finished'), stage('20-classify', 'finished')],
    })
    expect(stageSummary(done)).toBe('finished · 2/2')
  })
})
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd frontend && npm test`
Expected: FAIL — cannot resolve `./runStore`

- [ ] **Step 4: Write the run store**

`frontend/src/store/runStore.ts`:

```ts
import { create } from 'zustand'

import type { RunView, Usage } from '../api/runTypes'
import type { WsEvent } from '../api/types'

export type RunsById = Record<string, RunView>

/**
 * One agent's runs, newest first.
 *
 * `created_at` is UTC ISO-8601 with a `Z` suffix for every run the server
 * emits, and that format sorts correctly as a plain string — comparing the
 * strings avoids Date parsing, which would silently reorder rather than fail
 * if a timestamp ever arrived malformed.
 *
 * Exported as a plain function as well as a store method: a component can
 * select the raw `runs` map (a stable reference) and derive with `useMemo`,
 * instead of calling a method that allocates a fresh array on every store
 * change and re-renders on every unrelated run event.
 */
export function runsForAgent(runs: RunsById, agentPath: string): RunView[] {
  return Object.values(runs)
    .filter((run) => run.agent_path === agentPath)
    .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
}

/** Pending and running are the two live statuses; every other one has ended. */
const LIVE: ReadonlySet<RunView['status']> = new Set(['pending', 'running'])

export function activeRun(runs: RunsById, agentPath: string): RunView | undefined {
  return runsForAgent(runs, agentPath).find((run) => LIVE.has(run.status))
}

export function latestRun(runs: RunsById, agentPath: string): RunView | undefined {
  return runsForAgent(runs, agentPath)[0]
}

/**
 * What to print for a run's or a stage's token spend.
 *
 * A provider that reports no usage sets `usage_known: false`. Printing `0`
 * there would be a spend counter that lies — the same defect class as a canvas
 * that lies — so this says "unknown" instead. SPEC §8 meters spend; it does
 * not license inventing it.
 */
export function spendLabel(usage: Usage, usageKnown: boolean): string {
  if (!usageKnown) return 'unknown'
  return `${(usage.prompt_tokens + usage.completion_tokens).toLocaleString()} tok`
}

/** "20-classify · 1/2" — where a run stands, in one line. */
export function stageSummary(run: RunView): string {
  const done = run.stages.filter((s) => s.status === 'finished' || s.status === 'skipped').length
  const current =
    run.stages.find((s) => s.status === 'running') ?? run.stages.find((s) => s.status === 'failed')
  return `${current ? current.folder : run.status} · ${done}/${run.stages.length}`
}

interface RunStoreState {
  runs: RunsById
  seq: number
  resetRuns: () => void
  replaceRuns: (runs: RunView[], seq?: number) => void
  resyncRuns: (runs: RunView[]) => void
  upsertRun: (run: RunView) => void
  applyRunEvent: (event: WsEvent) => void
  runsForAgent: (agentPath: string) => RunView[]
  activeRun: (agentPath: string) => RunView | undefined
}

export const useRunStore = create<RunStoreState>((set, get) => ({
  runs: {},
  seq: 0,

  resetRuns: () => set({ runs: {}, seq: 0 }),

  // Same discipline as canvasStore.replaceFromServer: the server is
  // authoritative, so replace, never merge. A run the server stopped
  // reporting (deleted with the run route) disappears here too, instead of
  // lingering in the monitor as a run nothing can act on.
  replaceRuns: (runs, seq) =>
    set((state) => ({
      runs: Object.fromEntries(runs.map((run) => [run.run_id, run])),
      seq: seq ?? state.seq,
    })),

  // A full resync over a freshly opened socket, clearing the high-water mark
  // for the same reason canvasStore.resync does: after a backend restart the
  // hub's sequence begins at 1 again, and keeping the old mark would discard
  // every event from the new backend while the header still reads "open".
  resyncRuns: (runs) => get().replaceRuns(runs, 0),

  // For a RunView that arrives as an HTTP response (start, resume, cancel) —
  // still server truth, just not over the socket. It carries no `seq`, so it
  // cannot participate in the ordering; the run.changed frames that follow
  // overwrite it, and a run always ends with one. Writing it immediately is
  // what makes the Run button feel like it did something while the socket is
  // mid-reconnect.
  upsertRun: (run) => set((state) => ({ runs: { ...state.runs, [run.run_id]: run } })),

  applyRunEvent: (event) => {
    if (event.type !== 'run.changed') return
    if (event.seq <= get().seq) return // stale or duplicate frame
    const run = event.payload as RunView
    set((state) => ({ seq: event.seq, runs: { ...state.runs, [run.run_id]: run } }))
  },

  runsForAgent: (agentPath) => runsForAgent(get().runs, agentPath),
  activeRun: (agentPath) => activeRun(get().runs, agentPath),
}))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npm test`
Expected: all PASS

- [ ] **Step 6: Route `run.changed` and resync runs on every reconnect**

In `frontend/src/api/ws.ts`, add two imports and replace `socket.onopen` and
`socket.onmessage`:

```ts
import { api } from './client'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import type { WsEvent } from './types'
```

```ts
    socket.onopen = () => {
      attempt = 0
      store.getState().setConnection('open')
      onOpen()
      // SPEC §12: a dropped socket resyncs from the server. The project view
      // is the caller's job (it owns the project fetch); runs have no other
      // owner, so this module re-GETs them here. Without it the monitor keeps
      // rendering whatever it held when the socket died — and a run that
      // finished or failed during the outage would still read as running.
      api
        .listRuns(projectId)
        .then((result) => useRunStore.getState().resyncRuns(result.runs))
        .catch(() => {
          // Same transport as the socket: if this GET fails, the socket is
          // about to drop too and the next reconnect retries. Nothing is
          // invented meanwhile — the store keeps the last state the server
          // confirmed, and the header badge stops reading "open" the moment
          // the socket goes.
        })
    }

    socket.onmessage = (event) => {
      const frame = JSON.parse(event.data) as WsEvent
      // One numbered stream, two projections. A run's progress is not canvas
      // state — a stage finishing must not rewrite nodes and edges — so
      // `run.changed` goes to the run store alone. Each store keeps its own
      // high-water mark over the same `seq` sequence, which is enough: both
      // marks only ever move forward, and neither needs the other's.
      if (frame.type === 'run.changed') {
        useRunStore.getState().applyRunEvent(frame)
        return
      }
      store.getState().applyEvent(frame)
    }
```

- [ ] **Step 7: Give an agent node its running and failed states**

Replace `frontend/src/canvas/nodes/ObjectNode.tsx`'s component body (the
`CAN_SOURCE` / `CAN_TARGET` tables and the imports above it are unchanged apart
from the two new imports):

```tsx
import { latestRun, stageSummary, useRunStore } from '../../store/runStore'
```

```tsx
export function ObjectNode({ data }: NodeProps<ObjectNodeData>) {
  const { node } = data
  // The store now says which absence it is (SPEC §2/§12): `missing` is a real
  // problem — the backing file was expected and is gone — while `placeholder`
  // is the legitimate pre-run state of an Output that hasn't been materialized
  // yet. Style directly off that; no inference needed here.
  const missing = node.status === 'missing'
  const placeholder = node.status === 'placeholder'

  // Only an agent has runs. Selecting the RunView object itself, rather than
  // anything derived from it, is what keeps this node cheap: the reference
  // changes only when this agent's own run changed, so a `run.changed` frame
  // for another agent — and they arrive on every loop iteration — re-renders
  // nothing here.
  const run = useRunStore((s) => (node.type === 'agent' ? latestRun(s.runs, node.path) : undefined))
  const running = run !== undefined && (run.status === 'running' || run.status === 'pending')
  const failed = run !== undefined && run.status === 'failed'

  return (
    <div
      className={`wocai-node wocai-node-${node.type}${missing ? ' wocai-node-missing' : ''}${placeholder ? ' wocai-node-placeholder' : ''}${running ? ' wocai-node-running' : ''}${failed ? ' wocai-node-failed' : ''}`}
    >
      {CAN_TARGET[node.type] && <Handle type="target" position={Position.Left} />}
      <div className="wocai-node-badge">{node.type}</div>
      <div className="wocai-node-label" title={node.path}>
        {node.label}
      </div>
      {missing && <MissingBadge />}
      {placeholder && <div className="wocai-node-hint">not produced yet</div>}
      {run && running && (
        <div className="wocai-node-run" title={`run ${run.run_id}`}>
          {stageSummary(run)}
        </div>
      )}
      {run && failed && (
        // SPEC §5/§12: a failed run turns the node red *with the cause*. The
        // cause is the run's `reason` — the agent's fail_stage message, a
        // budget breach or an infrastructure error. It can be long, so the
        // card shows the headline and the full text is the hover title.
        <div className="wocai-node-flag" title={run.reason ?? 'no cause recorded'}>
          run failed
        </div>
      )}
      {CAN_SOURCE[node.type] && <Handle type="source" position={Position.Right} />}
    </div>
  )
}
```

- [ ] **Step 8: Write the agent settings pane**

`frontend/src/inspector/AgentSettings.tsx`:

```tsx
import { useEffect, useMemo, useState } from 'react'

import { api } from '../api/client'
import type { AgentSettingsView, Defaults, ModelView, RunView } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { RunReport } from '../runs/RunReport'
import { useCanvasStore } from '../store/canvasStore'
import { runsForAgent, spendLabel, stageSummary, useRunStore } from '../store/runStore'

function errorMessage(failure: unknown): string {
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

const BUDGET_FIELDS = [
  { key: 'stage_token_budget', label: 'Stage token budget' },
  { key: 'max_iterations', label: 'Max loop iterations' },
] as const

export function AgentSettings({
  projectId,
  agent,
  onOpenSettings,
}: {
  projectId: string
  agent: NodeView
  onOpenSettings: () => void
}) {
  // An agent node's path is always `agents/<slug>`; the run and settings
  // routes take the slug, the store keys runs by the full path.
  const slug = agent.path.split('/')[1]
  const runs = useRunStore((s) => s.runs)
  const upsertRun = useRunStore((s) => s.upsertRun)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const [settings, setSettings] = useState<AgentSettingsView | null>(null)
  const [models, setModels] = useState<ModelView[]>([])
  const [defaults, setDefaults] = useState<Defaults | null>(null)
  const [openReport, setOpenReport] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setError(null)
    Promise.all([
      api.getAgentSettings(projectId, slug),
      api.listModels(),
      api.getAppSettings(),
      api.listAgentRuns(projectId, slug),
    ])
      .then(([agentSettings, modelList, app, runList]) => {
        if (cancelled) return
        setSettings(agentSettings)
        setModels(modelList.models)
        setDefaults(app.defaults)
        // Upsert, not replaceRuns: this is one agent's slice of a store that
        // holds every agent's runs, and replacing would delete the rest.
        runList.runs.forEach(upsertRun)
      })
      .catch((failure) => {
        if (!cancelled) setError(errorMessage(failure))
      })
    return () => {
      cancelled = true
    }
  }, [projectId, slug, upsertRun])

  const mine = useMemo(() => runsForAgent(runs, agent.path), [runs, agent.path])
  const live = mine.find((run) => run.status === 'running' || run.status === 'pending')

  const save = (next: AgentSettingsView) => {
    setSettings(next)
    setError(null)
    api
      .saveAgentSettings(projectId, slug, next)
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => {
        setError(errorMessage(failure))
        // Snap the form back to server truth rather than leaving it showing a
        // value the server refused. The server is authoritative (SPEC §12);
        // this pane is a projection of it, including when a write fails.
        api.getAgentSettings(projectId, slug).then(setSettings).catch(() => {})
      })
  }

  const commitBudget = (key: (typeof BUDGET_FIELDS)[number]['key'], raw: string) => {
    if (!settings) return
    const trimmed = raw.trim()
    const value = trimmed === '' ? null : Number(trimmed)
    if (value !== null && (!Number.isInteger(value) || value <= 0)) {
      setError('A budget must be a whole number above zero, or blank to use the app default.')
      return
    }
    save({ ...settings, budgets: { ...settings.budgets, [key]: value } })
  }

  const act = (call: Promise<RunView>) => {
    setError(null)
    call.then(upsertRun).catch((failure) => setError(errorMessage(failure)))
  }

  const removeRun = (runId: string) => {
    // SPEC §7: files written by a run are records of something that happened
    // and are not undoable — deleting a run is the explicit escape hatch, so
    // it asks first, the way every other destructive canvas action does.
    if (!window.confirm(`Delete run ${runId} and its whole folder? This cannot be undone.`)) return
    setError(null)
    api
      .deleteRun(projectId, slug, runId)
      .then((res) => {
        replaceFromServer(res.project)
        return api.listRuns(projectId)
      })
      .then((result) => useRunStore.getState().replaceRuns(result.runs))
      .catch((failure) => setError(errorMessage(failure)))
  }

  if (!settings) return <div className="inspector-loading">Loading agent settings…</div>

  return (
    <div className="agent-settings">
      {error && (
        <div className="inspector-error" role="alert">
          {error}
        </div>
      )}

      <label className="settings-field">
        <span>Model</span>
        <select
          value={settings.model ?? ''}
          onChange={(event) => save({ ...settings, model: event.target.value || null })}
        >
          <option value="">Not set</option>
          {models.map((model) => (
            <option key={model.label} value={model.label}>
              {model.label}
            </option>
          ))}
        </select>
      </label>

      <div className="agent-settings-budgets">
        {BUDGET_FIELDS.map((field) => (
          <label className="settings-field" key={field.key}>
            <span>{field.label}</span>
            <input
              type="number"
              min={1}
              defaultValue={settings.budgets[field.key] ?? ''}
              // Blank means null means "use the app default", and the
              // placeholder shows what that default actually is — a blank box
              // with no number is a setting the user cannot reason about.
              placeholder={defaults ? String(defaults[field.key]) : 'app default'}
              onBlur={(event) => commitBudget(field.key, event.target.value)}
            />
          </label>
        ))}
      </div>

      <div className="agent-settings-run">
        <button type="button" onClick={() => act(api.startRun(projectId, slug))} disabled={!settings.model || live !== undefined}>
          Run
        </button>
        {!settings.model && (
          <p className="settings-problem">
            This agent has no model, so it cannot run. Pick one above, or{' '}
            <button type="button" className="link" onClick={onOpenSettings}>
              add a model in Settings
            </button>
            .
          </p>
        )}
        {live && <p className="settings-hint">A run is in progress: {stageSummary(live)}</p>}
      </div>

      <h3 className="agent-settings-heading">Runs</h3>
      <ul className="run-list">
        {mine.length === 0 && <li className="settings-empty">No runs yet.</li>}
        {mine.map((run) => (
          <li key={run.run_id} className={`run-item run-item-${run.status}`}>
            <div className="run-item-head">
              <code>{run.run_id}</code>
              <span className={`run-status run-status-${run.status}`}>{run.status}</span>
              <span className="run-spend">{spendLabel(run.usage, run.usage_known)}</span>
            </div>
            <div className="run-item-detail">
              {stageSummary(run)} · {run.model.label}
            </div>
            {run.reason && <div className="run-reason">{run.reason}</div>}
            <div className="run-item-actions">
              <button type="button" onClick={() => setOpenReport(openReport === run.run_id ? null : run.run_id)}>
                {openReport === run.run_id ? 'Hide report' : 'Report'}
              </button>
              {(run.status === 'running' || run.status === 'pending') && (
                <button type="button" onClick={() => act(api.cancelRun(projectId, slug, run.run_id))}>
                  Cancel
                </button>
              )}
              {(run.status === 'failed' || run.status === 'cancelled' || run.status === 'interrupted') && (
                // SPEC §5: a re-run resumes from the failed stage; earlier
                // stages' outputs are files that already exist.
                <button type="button" onClick={() => act(api.resumeRun(projectId, slug, run.run_id))}>
                  Resume
                </button>
              )}
              <button type="button" onClick={() => removeRun(run.run_id)}>
                Delete
              </button>
            </div>
            {openReport === run.run_id && <RunReport projectId={projectId} run={run} />}
          </li>
        ))}
      </ul>
    </div>
  )
}
```

- [ ] **Step 9: Write the run report reader**

`frontend/src/runs/RunReport.tsx`:

```tsx
import { useEffect, useState } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'

const FILES = ['run-report.md', 'run.log'] as const

/**
 * A run's written trail: `run-report.md` (what was done and why, SPEC §5) and
 * `run.log`.
 *
 * Deliberately an explicit GET through the ordinary file route, never a tail
 * of `file.changed` events. Progress travels as `run.changed`, which carries a
 * complete typed RunView; a log is a file you open. Streaming it would push
 * every loop iteration's log line through the canvas event path for a panel
 * that is usually closed.
 */
export function RunReport({ projectId, run }: { projectId: string; run: RunView }) {
  const [which, setWhich] = useState<(typeof FILES)[number]>('run-report.md')
  const [text, setText] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const path = `${run.agent_path}/runs/${run.run_id}/${which}`

  useEffect(() => {
    let cancelled = false
    setText(null)
    setError(null)
    api
      .readFile(projectId, path)
      .then((content) => {
        if (!cancelled) setText(content.text ?? '')
      })
      .catch((failure) => {
        if (!cancelled) setError(failure instanceof Error ? failure.message : 'Could not read it')
      })
    return () => {
      cancelled = true
    }
  }, [projectId, path])

  return (
    <div className="run-report">
      <div className="run-report-tabs">
        {FILES.map((file) => (
          <button
            key={file}
            type="button"
            className={`link${file === which ? ' run-report-tab-active' : ''}`}
            aria-pressed={file === which}
            onClick={() => setWhich(file)}
          >
            {file}
          </button>
        ))}
      </div>
      {error && <div className="inspector-error">{error}</div>}
      {/* An empty file is a real state, not an error: a run that has not
          reached its first finish_stage has written no report section yet. */}
      {text !== null && <pre className="run-report-body">{text || '(empty)'}</pre>}
      {text === null && !error && <div className="inspector-loading">Loading…</div>}
    </div>
  )
}
```

- [ ] **Step 10: Write the run monitor strip**

`frontend/src/runs/RunMonitor.tsx`:

```tsx
import { useMemo, useState } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { spendLabel, stageSummary, useRunStore } from '../store/runStore'

const LIVE = new Set<RunView['status']>(['pending', 'running'])
const RECENT_LIMIT = 4

/**
 * The strip along the bottom of the canvas (SPEC §4): active runs, the stage
 * each is on, per-stage progress, token spend. Hidden entirely when the
 * project has no runs at all, so an untouched project pays nothing for it.
 *
 * It reads `run.changed` state out of the store — it never tails `run.log`.
 */
export function RunMonitor({ projectId }: { projectId: string }) {
  const runs = useRunStore((s) => s.runs)
  const upsertRun = useRunStore((s) => s.upsertRun)
  const [collapsed, setCollapsed] = useState(false)

  const { live, recent } = useMemo(() => {
    const all = Object.values(runs).sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
    return {
      live: all.filter((run) => LIVE.has(run.status)),
      recent: all.filter((run) => !LIVE.has(run.status)).slice(0, RECENT_LIMIT),
    }
  }, [runs])

  if (live.length === 0 && recent.length === 0) return null

  const failed = recent.filter((run) => run.status === 'failed').length
  const summary =
    `${live.length} running` + (failed > 0 ? ` · ${failed} failed` : '') + ` · ${recent.length} recent`

  return (
    <section className="run-monitor" aria-label="Run monitor">
      <button
        type="button"
        className="run-monitor-bar"
        aria-expanded={!collapsed}
        onClick={() => setCollapsed(!collapsed)}
      >
        <span>Runs</span>
        <span className="run-monitor-summary">{summary}</span>
        <span aria-hidden="true">{collapsed ? '▴' : '▾'}</span>
      </button>

      {!collapsed && (
        <ul className="run-monitor-list">
          {[...live, ...recent].map((run) => (
            <li key={run.run_id} className={`run-row run-row-${run.status}`}>
              <span className="run-row-agent">{run.agent}</span>
              <span className={`run-status run-status-${run.status}`}>{run.status}</span>
              <span className="run-row-stage">{stageSummary(run)}</span>
              <span className="run-spend">{spendLabel(run.usage, run.usage_known)}</span>
              {/* The cause travels with the run, so the strip can state it
                  without anyone opening the report first. */}
              {run.reason && (
                <span className="run-row-reason" title={run.reason}>
                  {run.reason}
                </span>
              )}
              {LIVE.has(run.status) && (
                <button
                  type="button"
                  onClick={() => {
                    api
                      .cancelRun(projectId, run.agent, run.run_id)
                      .then(upsertRun)
                      // A cancel that fails leaves the run exactly as the
                      // server still reports it; the next run.changed frame
                      // is the truth either way.
                      .catch(() => {})
                  }}
                >
                  Cancel
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
```

- [ ] **Step 11: Wire the pane, the strip and the Settings door into the shell**

In `frontend/src/inspector/Inspector.tsx`, import `AgentSettings`, take the new
prop, and render the pane above the soul editor:

```tsx
import { AgentSettings } from './AgentSettings'
```

```tsx
export function Inspector({
  projectId,
  onOpenSettings,
}: {
  projectId: string
  onOpenSettings: () => void
}) {
```

```tsx
      ) : node.type === 'agent' ? (
        // Settings above the soul: the model and the Run button are what a
        // user comes to an agent for; `soul.md` is the long read below them.
        <>
          <AgentSettings projectId={projectId} agent={node} onOpenSettings={onOpenSettings} />
          <FilePane projectId={projectId} path={`${node.path}/soul.md`} />
        </>
      ) : node.type === 'workflow' ? (
```

In `frontend/src/App.tsx`, reset the run store alongside the canvas store when
the project changes, pass the prop, and render the strip:

```tsx
import { RunMonitor } from './runs/RunMonitor'
import { useRunStore } from './store/runStore'
```

```tsx
  const resetRuns = useRunStore((s) => s.resetRuns)

  useEffect(() => {
    if (!projectId) return
    reset()
    // Runs are per project too. Without this, switching projects would show
    // the previous project's runs until the socket's resync landed.
    resetRuns()
    const dispose = connectCanvasSocket(projectId, () => { void resync() })
    return dispose
  }, [projectId, reset, resetRuns, resync])
```

```tsx
      <Palette />
      <Canvas projectId={projectId} />
      <Inspector projectId={projectId} onOpenSettings={() => setShowSettings(true)} />
      <RunMonitor projectId={projectId} />
```

- [ ] **Step 12: Style the running states and the strip**

Append to `frontend/src/app.css`, and change the two `.app` grid properties so
the strip is a real row rather than an overlay — an overlay would sit on top of
the unplaced-files tray, which lives in the same corner:

```css
.app {
  grid-template-rows: 48px 1fr auto;
  grid-template-areas:
    'header header header'
    'palette canvas inspector'
    'runs runs runs';
}
```

```css
/* A running agent glows; a failed one is red with its cause (SPEC §5, §12) */
.wocai-node-running {
  border-color: #2563eb;
  animation: wocai-glow 1.6s ease-in-out infinite;
}

@keyframes wocai-glow {
  0%,
  100% {
    box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.14);
  }
  50% {
    box-shadow: 0 0 0 6px rgba(37, 99, 235, 0.3);
  }
}

/* A pulsing node is a status indicator, not decoration: keep the colour, drop
   the motion for anyone who asked the OS for less of it. */
@media (prefers-reduced-motion: reduce) {
  .wocai-node-running {
    animation: none;
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.24);
  }
}

.wocai-node-failed {
  border-color: #dc2626;
  background: #fef2f2;
}

.wocai-node-run {
  margin-top: 4px;
  font-size: 11px;
  color: #1d4ed8;
}

/* Run monitor strip */
.run-monitor {
  grid-area: runs;
  border-top: 1px solid #e5e4e7;
  background: #fafafa;
  max-height: 30vh;
  display: flex;
  flex-direction: column;
}

.run-monitor-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 6px 12px;
  background: none;
  border: none;
  cursor: pointer;
  font: inherit;
  font-weight: 600;
  text-align: left;
}

.run-monitor-summary {
  flex: 1;
  font-weight: 400;
  font-size: 12px;
  color: #6b6d76;
}

.run-monitor-list {
  list-style: none;
  margin: 0;
  padding: 0 12px 8px;
  overflow-y: auto;
}

.run-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 0;
  font-size: 12px;
  border-top: 1px solid #eeedf0;
}

.run-row-agent {
  font-weight: 600;
  min-width: 120px;
}

.run-row-stage {
  flex: 1;
  color: #6b6d76;
}

.run-row-reason {
  max-width: 340px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #991b1b;
}

.run-status {
  text-transform: uppercase;
  font-size: 10px;
  letter-spacing: 0.04em;
  border-radius: 999px;
  padding: 1px 8px;
  background: rgba(107, 109, 118, 0.15);
  color: #3f4149;
}

.run-status-running,
.run-status-pending {
  background: rgba(37, 99, 235, 0.15);
  color: #1d4ed8;
}

.run-status-finished {
  background: rgba(16, 185, 129, 0.15);
  color: #065f46;
}

.run-status-failed,
.run-status-interrupted {
  background: rgba(239, 68, 68, 0.15);
  color: #991b1b;
}

.run-spend {
  font-variant-numeric: tabular-nums;
  color: #6b6d76;
}

/* Agent settings pane inside the inspector */
.agent-settings {
  padding: 12px;
  border-bottom: 1px solid #e5e4e7;
  overflow-y: auto;
  flex-shrink: 0;
  max-height: 55%;
}

.agent-settings-budgets {
  display: flex;
  gap: 8px;
}

.agent-settings-budgets > .settings-field {
  flex: 1;
}

.agent-settings-run {
  margin: 4px 0 8px;
}

.agent-settings-heading {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #6b6d76;
  margin: 12px 0 6px;
}

.run-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.run-item {
  border: 1px solid #e5e4e7;
  border-radius: 6px;
  padding: 6px 8px;
  font-size: 12px;
}

.run-item-failed {
  border-color: #fca5a5;
  background: #fef2f2;
}

.run-item-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.run-item-head code {
  flex: 1;
  font-size: 11px;
}

.run-item-detail {
  color: #6b6d76;
  margin-top: 2px;
}

.run-reason {
  margin-top: 4px;
  color: #991b1b;
}

.run-item-actions {
  display: flex;
  gap: 6px;
  margin-top: 6px;
}

.run-report {
  margin-top: 8px;
  border-top: 1px solid #e5e4e7;
  padding-top: 6px;
}

.run-report-tabs {
  display: flex;
  gap: 10px;
  margin-bottom: 4px;
}

.run-report-tab-active {
  font-weight: 600;
  text-decoration: none;
  color: #1f2028;
}

.run-report-body {
  margin: 0;
  max-height: 260px;
  overflow: auto;
  background: #f4f4f6;
  border-radius: 4px;
  padding: 8px;
  font-size: 11px;
  white-space: pre-wrap;
  word-break: break-word;
}
```

- [ ] **Step 13: Run the tests and the typecheck**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: all tests PASS, no type errors.

- [ ] **Step 14: Verify by hand**

The states that need no model call, first — these cost nothing and cover the
"nothing configured yet" path a first-run user meets:

1. Open a project with one agent that has no model. Select it. Confirm the
   agent pane shows a **Model** select reading "Not set", a disabled **Run**
   button, and the line "This agent has no model, so it cannot run" with a
   working **add a model in Settings** link.
2. Confirm the budget inputs are empty and their placeholders show the actual
   app-default numbers from Settings (change a default in Settings, come back,
   and confirm the placeholder followed).
3. Confirm the run monitor strip is **not rendered at all** — the canvas
   reaches the bottom of the window.

Then one small run against the configured model. This is a real call and is
deliberately manual, the same allowance the phase's live smoke uses; no
automated test in this plan spends a token.

4. Set the agent's model to the configured entry and press **Run**. Confirm the
   node starts glowing within a second and shows its stage line
   (`10-extract · 0/2`), and that the strip appears at the bottom naming the
   agent, the stage and a token count.
5. Confirm the token count rises as stages progress, and that it reads
   **unknown** — never 0 — if the provider reports no usage.
6. Let it finish. Confirm output files appear as Output nodes on the canvas,
   the node stops glowing, and the run's **Report** button shows
   `run-report.md` with one `## Stage <nn> — <date>` section per stage.
7. Collapse and expand the strip with the header button, and confirm the
   collapsed line still states how many runs are running and failed.
8. Force a failure (point a stage's `rules.md` at a file that does not exist so
   the agent calls `fail_stage`). Confirm the node turns red, reads
   "run failed", and that hovering it shows the full cause; confirm the same
   cause appears in the strip and in the run list.
9. Press **Resume** on the failed run and confirm the run restarts at the
   failed stage, not at stage one.
10. With a run in flight, stop the backend container, watch the header badge go
    to "closed", start it again, and confirm that on reconnect the strip
    matches the server — a run that finished during the outage must not still
    read as running.
11. Tab to the Run button and press it with the keyboard; tab through the run
    list and confirm Report, Cancel, Resume and Delete are all reachable.

The automated end-to-end version of steps 4–6 — drop input → wire agent → run
against the fake LLM → output node appears — is the Playwright happy path in
this phase's exit-test task, not here.

- [ ] **Step 15: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: both green. No commit — this repository does not use git.

---

## Task 16: The Phase 2 integration test

Delivers TASK-025's automated half and closes TASK-008. One test, through the
real HTTP API, driving a real two-stage workflow whose first stage crashes a
script and recovers from it, and asserting the outputs land on the canvas. The
only thing that is not real is the model.

This is the test that says Phase 2 works. Write it so a failure points at the
part that broke, not just at "the run failed".

**Files:**
- Test: `backend/tests/test_phase2_integration.py`

- [ ] **Step 1: Write the test**

```python
"""Phase 2's exit criterion, minus the live model (SPEC §13, §15).

Everything here is the real thing — the API, the store, canvas.json, the run
manager, the loop, the toolset, the scope gate, the script executor, real
subprocesses, real files on disk. The model is scripted, which is what makes
the run deterministic and free.
"""

import asyncio
import re
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import ScriptedModel, finish, tool
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry

BROKEN = "rows = ['a', 'b']\nopen('10-items.csv', 'w').write(rows)\n"
FIXED = "rows = ['a', 'b']\nopen('10-items.csv', 'w').write('\\n'.join(rows) + '\\n')\n"


def with_run_folder(make_reply):
    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[0].content or "")
        assert found, "the stage context no longer names the run folder"
        # The context states it in a sentence, so the capture picks up the
        # full stop. A path segment ending in "." is refused by
        # validate_segment, and the resulting tool error is a confusing way
        # to learn that a test helper mis-parsed a prompt.
        return make_reply(found.group(1).rstrip("."))

    return reply


class OneModel(ModelManager):
    def __init__(self, config, adapter):
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
def script() -> ScriptedModel:
    return ScriptedModel(
        [
            # Stage 10: write a script, run it, watch it crash, fix it, rerun,
            # finish. This is SPEC §5's self-recovery, played out for real.
            with_run_folder(lambda run: tool("write_file", path=f"{run}/build.py", text=BROKEN)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/build.py")),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/build.py", text=FIXED)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/build.py")),
            with_run_folder(
                lambda run: finish(
                    [f"{run}/10-items.csv"],
                    "Wrote the item list. The first build script passed a list to "
                    "write(); I fixed it to join the rows and reran.",
                )
            ),
            # Stage 20: read what stage 10 produced, write the report.
            with_run_folder(lambda run: tool("read_file", path=f"{run}/10-items.csv")),
            with_run_folder(
                lambda run: tool("write_file", path=f"{run}/report.md", text="# Report\n\n2 items.\n")
            ),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Reported on 2 items.")),
        ]
    )


@pytest.fixture
async def app_client(tmp_path: Path, monkeypatch, script):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="k")
    )
    app = create_app(model_manager=OneModel(config, script))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        yield http, app, tmp_path


async def test_a_multi_stage_run_recovers_from_a_crash_and_lands_on_the_canvas(
    app_client, script
):
    http, app, tmp_path = app_client

    # 1. Build the project the way a user would: through the API.
    await http.post("/api/projects", json={"name": "smoke"})
    agent = await http.post(
        "/api/projects/smoke/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
    )
    agent_id = agent.json()["node_id"]
    for name in ("extract", "report"):
        assert (
            await http.post("/api/projects/smoke/agents/extractor/stages", json={"name": name})
        ).status_code == 200
    imported = await http.post(
        "/api/projects/smoke/files",
        data={"x": "0", "y": "200"},
        files={"uploads": ("source.csv", b"a\nb\n", "text/csv")},
    )
    input_id = next(
        node["id"] for node in imported.json()["project"]["canvas"]["nodes"] if node["type"] == "input"
    )
    assert (
        await http.post(
            "/api/projects/smoke/edges",
            json={"source": input_id, "target": agent_id, "type": "data_in"},
        )
    ).status_code == 200
    placeholder = await http.post(
        "/api/projects/smoke/outputs",
        json={"agent": "extractor", "filename": "report.md", "position": {"x": 400, "y": 0}},
    )
    output_id = placeholder.json()["node_id"]
    assert (
        await http.post(
            "/api/projects/smoke/edges",
            json={"source": agent_id, "target": output_id, "type": "data_out"},
        )
    ).status_code == 200
    await http.patch(
        "/api/projects/smoke/agents/extractor/settings",
        json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
    )

    # The Output is a placeholder until a run materializes it (SPEC §2).
    nodes = {n["id"]: n for n in (await http.get("/api/projects/smoke")).json()["canvas"]["nodes"]}
    assert nodes[output_id]["status"] == "placeholder"

    # 2. Run it.
    started = await http.post("/api/projects/smoke/agents/extractor/runs")
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)

    # 3. The run finished, both stages ran, and the crash genuinely happened.
    final = (await http.get(f"/api/projects/smoke/agents/extractor/runs/{run_id}")).json()
    assert final["status"] == "finished", final["reason"]
    assert [stage["status"] for stage in final["stages"]] == ["finished", "finished"]
    assert script.saw_tool_result_containing("TypeError"), (
        "the deliberately broken script did not crash, so this test proved nothing "
        "about self-recovery"
    )

    # 4. The failed attempt is still on disk. That trail is the point (SPEC §5).
    run_folder = tmp_path / "projects/smoke/agents/extractor/runs" / run_id
    assert (run_folder / "build.py").read_text() == FIXED
    assert (run_folder / "10-items.csv").read_text() == "a\nb\n"

    # 5. The report reads truthfully, in the house style.
    report = (run_folder / "run-report.md").read_text()
    assert "## Stage 10 —" in report and "## Stage 20 —" in report
    assert "passed a list to write()" in report  # the agent's own account, verbatim
    assert "iterations" in report

    # 6. run.log recorded the loop.
    log = (run_folder / "run.log").read_text()
    assert "[tool_call]" in log and "[iteration]" in log

    # 7. The canvas tells the truth. The placeholder resolved to this run's
    #    file. The other DECLARED output got its own node. The build script the
    #    agent wrote along the way did NOT become a node (delta B's ruling) but
    #    is listed in the unplaced tray, so nothing that happened is hidden.
    view = (await http.get("/api/projects/smoke")).json()
    nodes = {n["id"]: n for n in view["canvas"]["nodes"]}
    assert nodes[output_id]["path"] == f"agents/extractor/runs/{run_id}/report.md"
    assert nodes[output_id]["status"] == "ok"
    produced = {n["path"] for n in view["canvas"]["nodes"] if n["type"] == "output"}
    assert f"agents/extractor/runs/{run_id}/10-items.csv" in produced
    assert f"agents/extractor/runs/{run_id}/build.py" not in produced
    assert f"agents/extractor/runs/{run_id}/build.py" in view["unplaced"]

    # 8. No secret anywhere in the project folder (SPEC §3, §8).
    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            assert "api_key" not in path.read_text(errors="ignore")


async def test_the_same_run_resumed_after_a_failure_completes(app_client):
    """SPEC §5: "re-running after a failure resumes from the failed stage".
    Driven through the API, on the same run folder."""
    http, app, tmp_path = app_client
    from tests.fake_llm import fail

    await http.post("/api/projects", json={"name": "smoke"})
    await http.post(
        "/api/projects/smoke/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
    )
    for name in ("extract", "report"):
        await http.post("/api/projects/smoke/agents/extractor/stages", json={"name": name})
    await http.patch(
        "/api/projects/smoke/agents/extractor/settings",
        json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
    )

    app.state.models._adapter = ScriptedModel([fail("no usable input", "a source file")])
    run_id = (await http.post("/api/projects/smoke/agents/extractor/runs")).json()["run_id"]
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)
    assert (await http.get(f"/api/projects/smoke/agents/extractor/runs/{run_id}")).json()[
        "status"
    ] == "failed"

    app.state.models._adapter = ScriptedModel(
        [finish([], "Recovered."), finish([], "Second stage.")]
    )
    resumed = await http.post(f"/api/projects/smoke/agents/extractor/runs/{run_id}/resume")
    assert resumed.status_code == 200, resumed.text
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)

    final = (await http.get(f"/api/projects/smoke/agents/extractor/runs/{run_id}")).json()
    assert final["status"] == "finished"
    assert final["stages"][0]["attempts"] == 2
    report = (
        tmp_path / "projects/smoke/agents/extractor/runs" / run_id / "run-report.md"
    ).read_text()
    # Both attempts on the record — the failure is not erased by the success.
    assert report.count("## Stage 10 —") == 2
    assert "(FAILED)" in report
```

- [ ] **Step 2: Run it**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_phase2_integration.py -v`
Expected: PASS.

- [ ] **Step 3: Full checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Run: `cd frontend && npm test && npx tsc -b --noEmit`

---

## Task 17: Phase 2 exit test, live smoke, and documentation housekeeping

Delivers TASK-025's manual half and the phase's housekeeping. This task writes
**no application code**. Its output is a run record and updated docs.

**Files:**
- Create: `.docs/plans/phase-2-exit-test.md`
- Modify: `.docs/architecture.md`, `.claude/CLAUDE.md`, `.docs/todo.md`,
  `.docs/todo_done.md`

- [ ] **Step 1: Run the exit test and record what actually happened**

Follow this script exactly, writing the **real** result of each step into
`.docs/plans/phase-2-exit-test.md`. Record what happened, not what was
expected. A discrepancy found and logged is the intended outcome of an exit
test; a discrepancy smoothed over is a defect in the record
(`.claude/rules/rules.md`, run-report discipline). Phase 1's exit test
(`.docs/plans/phase-1-exit-test.md`) is the model to follow — it passed with
two discrepancies and said so.

1. `docker compose -f docker-compose.dev.yml up -d --build` and
   `cd frontend && npm run dev`.
2. Open Settings. Add the model: label `zai`, base URL
   `https://api.z.ai/api/paas/v4`, model `glm-5.3-flash`, key file `zai.key`.
   **Confirm the base URL against z.ai's current documentation first** rather
   than trusting this line. Click Test connection. Record the latency and the
   reply.
3. Confirm in the browser's network tab that **no response body contains the
   key**. Search the whole response for any 8-character substring of the key
   file's content. Record the method used, not just the conclusion.
4. Create project `phase2`. Drop a small real input file onto the canvas —
   a CSV of a dozen rows is enough. The point is the loop, not the model.
5. Create agent `extractor`. Write a real `soul.md` in the inspector. Set its
   model to `zai`.
6. Add stages `10-extract` and `20-report`. Write real `rules.md` for each:
   stage 10 counts the rows and writes `10-items.csv`; stage 20 reads that and
   writes `report.md`. Keep them small and unambiguous.
7. Wire the Input to the agent. Create an Output placeholder `report.md` and
   wire the agent to it. Confirm it renders as a placeholder, not as missing.
8. Press Run. Watch the run monitor: record the stage transitions, the token
   spend as it moves, and whether the agent node glows.
9. When it finishes, read `runs/<run-id>/run-report.md` on the host. **Judge
   whether it is truthful** — does it describe what the files show actually
   happened? Record the verdict, quoting the report.
10. Confirm the Output node now points at `runs/<run-id>/report.md` and reads
    `ok`, and that any undeclared file the run produced appears as its own
    Output node.
11. **Force a crash.** Edit stage 10's `rules.md` to require a script that will
    fail on first attempt (for example: "write and run a script that uses
    `pandas` to count the rows; it must write `10-items.csv`"), then run again
    on a fresh run. Record whether the agent recovered on its own, how many
    iterations it took, and what the report says about it. If it did **not**
    recover, that is a finding, not a test failure — record it with the log.
12. **Force a failure.** Delete the Input file on the host and press Run.
    Record the exact refusal message and confirm it names what must be fixed.
13. Restart the container mid-run (`docker compose ... restart backend` while a
    run is going). Reload the browser. Confirm the run reads `interrupted`, not
    `running`, and that `run.json` on disk was **not** rewritten. Then resume it
    and confirm it completes.
14. Record total tokens spent across the whole exit test.

- [ ] **Step 2: Update `.docs/architecture.md`**

Replace the status line and every "does not exist yet" claim about Phase 2 with
what is now true. Add to the component map: the config store, the model
adapter, the runtime packages and the script executor, each with its real
module path. Add the run folder's contents (`run.json`, `run-report.md`,
`run.log`) to the on-disk contract, and note that `run.json` is the second
app-managed file (delta A). Add the new error codes to the error vocabulary.
Do not describe anything the exit test found broken as if it works.

- [ ] **Step 3: Update `.claude/CLAUDE.md`**

"What This Project Does" currently says Phase 2 has not started and that
SPEC.md is the authority for everything unbuilt. Rewrite the Status paragraph
for the real state. "How to Run" gains the model-configuration step: the app
needs at least one model in `/data/config` before an agent can run, and a
pointer to how to add one. Keep saying plainly that the production image is
still Phase 5, TASK-041, because it is.

- [ ] **Step 4: Amend `Wocai/SPEC.md` for the six approved deltas**

The user ruled on all fourteen deltas on 2026-09-03 (CR-002 in
`.docs/todo.md`). Six change what the spec says and are approved, so the spec
now has to say them — a spec that describes behavior the app does not have is
the "no stale documentation" rule failing at the top of the tree.

Make these edits and no others. Keep the spec's register: it describes
intended behavior and contains no code.

- **§3** (the project-on-disk contract): the run folder gains `run.json`
  beside `run-report.md` and `run.log`. Say that `canvas.json` and `run.json`
  are the two app-managed files, and that `run.json` holds run status,
  per-stage token spend and the resume point — none of which can be derived
  from file presence. (delta A)
- **§5, run lifecycle step 5**: replace "creating nodes for
  undeclared-but-produced outputs" with the ruled behavior — only files the
  agent declared through `finish_stage` become Output nodes; other files the
  run produced stay in the run folder and surface in the unplaced-files tray.
  (delta B)
- **§5, the agent loop table**: `write_file`'s scope excludes the run's own
  `run.json`, `run-report.md` and `run.log`. Say why in one clause: the
  agent's account of a stage reaches the report through `finish_stage`.
  (delta C)
- **§5, run lifecycle step 4**: the stage section heading may carry a
  `(FAILED)` or `(CANCELLED)` suffix, one section is appended per attempt,
  and each section ends with a line recording outputs, iterations and token
  spend. (delta F)
- **§5, "the run fails loudly"**: add the fourth ending — the backend stopped
  while the run was in progress, reported as `interrupted` and resumable.
  (delta H)
- **§8, "A model entry"**: the key may be given inline **or** as the name of a
  file in the mounted `config/` folder, so a key already on disk is never
  copied into a second place. (delta L)

- [ ] **Step 5: Move the finished tasks and close CR-002**

Move TASK-008 and TASK-014 through TASK-025 from `.docs/todo.md` to
`.docs/todo_done.md`, each with a one-paragraph record of what was delivered
and where it lives — matching the style of the Phase 1 entries already there.
Update both tally lines.

Mark CR-002's fourteen deltas as ruled and applied, naming the six that
produced the SPEC.md amendment in Step 4.

Log every discrepancy the exit test found as a BUG entry, with the evidence
from the run record. A discrepancy found and logged is the intended outcome of
an exit test; one that is quietly fixed while nobody is looking is not.

- [ ] **Step 6: Final checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: green. Phase 2 is complete; Phase 3 begins with TASK-026.

---

## Notes for the executor

**What this plan deliberately does not build.** No Assistant, no chat panel, no
history log, no undo, no file watcher, no production image, no Playwright, no
output pinning. `history/` stays empty until Phase 4. If a task seems to need
one of these, it does not — re-read the task.

**Where Phase 3 hooks in.** `run_loop` takes a `Toolset` Protocol and an
adapter; the Assistant is a different toolset and a different system prompt
through the same function. `create_app(model_manager=...)` is already the seam
for injecting a model. `app.json` already holds `assistant_model`. Do not add
Assistant code here.

**Where Phase 4 hooks in.** `ProjectStore.apply` still has exactly one
insertion point for the history entry, now covering all three handler tables.
`Author(kind="agent_run")` is already recorded on every runtime write, which is
what makes SPEC §7's "undoability follows the author" implementable without
revisiting this phase.

**If the spec turns out to be wrong.** Stop and raise it with the user; log it
under CR-001. Do not quietly implement something else. Fourteen such points are
already logged in this plan's spec-delta table — read it before assuming a
fifteenth is new.

**The one thing not to compromise.** No automated test spends a token, and no
key reaches the frontend, a project folder, a log line or a run report. If a
task seems to require either, it is the wrong task.
