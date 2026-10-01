### Task 2: Per-user config store and `/me` routes

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D1 (every commit green: fix the frontend fixtures and keep the UI reading the Assistant model until Task 7).

Contract note: `tests/test_projects_api.py` does not exist. The rename and delete checks for pins and layouts are in `tests/test_me_api.py`. RF5 replaces `test_the_assistant_model_counts_as_a_use` in `tests/test_config_api.py`.
Contract note: a corrupt `settings.json` gives the new error code `invalid_config` (HTTP 409). `app.json` uses `not_found` for the same fault, but a 404 for a file that exists is not correct. `layout_too_large` is HTTP 413.

**Agent:** backend-developer.

**Security review (security-expert):** Step 3 (`user_config.py`: user id and project id checks, `resolve_in_project` on every path, mode 0600, the key refusal on the memory) and Step 4 (`api/me.py`: each route keyed by `author.id` only).

**Files:**
- Create: `backend/wocai/store/user_config.py`, `backend/wocai/api/me.py`, `backend/tests/user_helpers.py`
- Modify: `backend/wocai/store/config.py:1-16` (imports, `MEMORY_FILE`), `:140-143` (`AppSettings`), `:287-309` (memory methods), `:352-354` (`_refuse_secret`)
- Modify: `backend/wocai/api/config.py:1-13` (imports), `:122-157` (`delete_model`), `:180-208` (`write_app_settings`, `MemoryText`, `/config/memory`)
- Modify: `backend/wocai/api/deps.py:1-60` (`get_user_config`), `backend/wocai/api/__init__.py:4-27` (mount `me`), `backend/wocai/api/projects.py:1-14, 67-101` (rename, delete)
- Modify: `backend/wocai/main.py:13-28` (imports), `:46-84` (`_STATUS_FOR_CODE`), `:116-118`, `:214-217`, `:249-257` (`user_config` on `app.state`)
- Modify: `backend/wocai/assistant/service.py:24-26, 50-69, 123-128, 152, 196-204`; `backend/wocai/assistant/tools.py:68, 423-444, 800-846`
- Modify (callers): `backend/tests/e2e_backend.py:29, 75`; `backend/tests/phase_harness.py:21, 71`; `backend/tests/test_assistant_api.py:36, 85`; `backend/tests/test_assistant_service.py:40, 56-58, 252, 273-275, 321-323`; `backend/tests/test_undo_turn.py:13, 45, 51`; `backend/tests/test_masking_integration.py:35, 283-285, 464-467, 538-541`; `backend/tests/test_assistant_memory.py:16-43, 54-198`; `backend/tests/test_assistant_authoring_tools.py:75-78`; `backend/tests/test_assistant_canvas_tools.py:55-58`; `backend/tests/test_phase8c_assistant.py:234-238`; `backend/tests/test_config_store.py:164-174, 183-193, 232-272`; `backend/tests/test_api.py:159, 177-191, 296, 570-584`; `backend/tests/test_config_api.py:214-225`
- Test: `backend/tests/test_user_config.py` (new), `backend/tests/test_me_api.py` (new), `backend/tests/test_config_api.py`
- Generated: `backend/openapi.json`, `frontend/src/api/generated.ts`

**Interfaces:**
- Consumes: `ConfigStore` (`config_root`, `contains_secret`, `entry`), `_write_atomic`, `memory_line`, `remove_fact`, `MEMORY_HEADING_APP`, `validate_segment`, `validate_project_id`, `resolve_in_project`, `current_author()`.
- Produces: `wocai.store.user_config` with `Theme`, `Accent`, `TextSize`, `PaletteMode`, `LAYOUT_MAX_BYTES = 65_536`, `USERS_DIR = "users"`, `Appearance`, `UserSettings`, `ProjectLayout`, `UserConfigStore` (`settings`, `save_settings`, `layout`, `save_layout`, `delete_layout`, `read_memory`, `write_memory`, `append_memory`, `remove_memory`, `users`, `users_of_model`, `rename_project`, `forget_project`), exactly as the contract gives them. `api/deps.get_user_config(request) -> UserConfigStore`. `api/me.py`: `GET/PATCH /me/settings` (`UserSettingsPatch`), `PUT/DELETE /me/pins/{project_id}`, `GET/PUT/DELETE /me/layouts/{project_id}` (`LayoutView`), `GET/PUT /me/memory` (`MemoryText`). `AppSettings` has no `assistant_model`. `ConfigStore` has no memory methods and no `MEMORY_FILE`. `/config/memory` is removed. `AssistantService(..., user_config=...)` and `AssistantToolset(..., user_config=..., user=...)`. Test helper `tests.user_helpers.set_assistant_model(config, label, user="local") -> UserConfigStore`.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_user_config.py` (new):

```python
"""Phase 9 Task 2 (R1): the per-user config store — the settings, the panel
layouts and the app-wide Assistant memory of one user, in
config/users/<user>/. Config, not project state: no history entry."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from tests.test_config_store import SECRET, entry
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.user_config import (
    LAYOUT_MAX_BYTES,
    Appearance,
    ProjectLayout,
    UserConfigStore,
    UserSettings,
)


@pytest.fixture
def config(tmp_path: Path) -> ConfigStore:
    (tmp_path / "config").mkdir()
    return ConfigStore(config_root=tmp_path / "config")


@pytest.fixture
def users(config: ConfigStore) -> UserConfigStore:
    return UserConfigStore(config)


def a_layout() -> ProjectLayout:
    return ProjectLayout(dockview={"grid": {"root": {"type": "branch"}}, "panels": {}}, palette="expanded")


def test_settings_have_defaults_before_any_file_exists(users, tmp_path):
    assert users.settings("local") == UserSettings()
    assert users.settings("local").appearance == Appearance(theme="auto", accent="blue", text_size="default")
    assert not (tmp_path / "config" / "users").exists()


def test_settings_round_trip_in_the_users_folder(users, tmp_path):
    saved = UserSettings(
        appearance=Appearance(theme="dark", accent="green", text_size="large"),
        assistant_model="glm",
        pins=["beta", "alpha"],
    )
    users.save_settings("local", saved)
    assert users.settings("local") == saved
    on_disk = json.loads((tmp_path / "config" / "users" / "local" / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["pins"] == ["beta", "alpha"] and on_disk["assistant_model"] == "glm"


@pytest.mark.parametrize(
    "raw", [b"{not json", b'{"appearance": {"theme": "neon"}}', b'{"pins": "demo"}', b"\xff"]
)
def test_a_corrupt_settings_file_is_a_named_error_and_is_not_repaired(users, tmp_path, raw):
    """RF4: a hand-edited settings.json that does not parse is named; it is
    never read as the defaults, because a save over it would lose the pins
    and the model the user chose."""
    folder = tmp_path / "config" / "users" / "local"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_bytes(raw)
    with pytest.raises(PathError) as exc:
        users.settings("local")
    assert exc.value.code == "invalid_config"
    assert "config/users/local/settings.json" in exc.value.message
    assert (folder / "settings.json").read_bytes() == raw


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "con", "x:y"])
def test_a_user_id_that_is_not_one_safe_name_is_refused(users, bad):
    with pytest.raises(PathError) as exc:
        users.settings(bad)
    assert exc.value.code == "invalid_name"


@pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")
def test_a_link_in_the_users_folder_does_not_take_a_read_out_of_it(users, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "settings.json").write_text('{"assistant_model": "x"}', encoding="utf-8")
    (tmp_path / "config" / "users").mkdir()
    os.symlink(outside, tmp_path / "config" / "users" / "evil")
    with pytest.raises(PathError) as exc:
        users.settings("evil")
    assert exc.value.code == "path_outside_project"


def test_a_layout_round_trips_per_user_and_project(users):
    assert users.layout("local", "demo") is None
    users.save_layout("local", "demo", a_layout())
    assert users.layout("local", "demo") == a_layout()
    assert users.layout("local", "other") is None
    assert users.layout("ana", "demo") is None
    users.delete_layout("local", "demo")
    assert users.layout("local", "demo") is None
    users.delete_layout("local", "demo")  # nothing to delete is not an error


@pytest.mark.parametrize(
    "text", ["{not json", '{"dockview": {}, "palette": "sideways"}', '{"palette": "collapsed"}']
)
def test_a_corrupt_layout_reads_as_no_layout_and_is_logged(users, tmp_path, text, caplog):
    """RF4: a bad layout is ignored; the shell then opens the default layout."""
    folder = tmp_path / "config" / "users" / "local" / "layouts"
    folder.mkdir(parents=True)
    (folder / "demo.json").write_text(text, encoding="utf-8")
    assert users.layout("local", "demo") is None
    assert "config/users/local/layouts/demo.json" in caplog.text


def test_an_oversized_layout_is_refused_on_save_and_ignored_on_read(users, tmp_path):
    big = ProjectLayout(dockview={"blob": "x" * LAYOUT_MAX_BYTES})
    with pytest.raises(PathError) as exc:
        users.save_layout("local", "demo", big)
    assert exc.value.code == "layout_too_large"
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "demo.json").exists()
    folder = tmp_path / "config" / "users" / "local" / "layouts"
    folder.mkdir(parents=True)
    (folder / "demo.json").write_text(big.model_dump_json(), encoding="utf-8")
    assert users.layout("local", "demo") is None


@pytest.mark.parametrize("bad", ["..", "a/b", "x:y"])
def test_a_layout_for_a_project_id_that_is_not_one_safe_name_is_refused(users, bad):
    with pytest.raises(PathError):
        users.save_layout("local", bad, a_layout())


def test_memory_lives_in_the_users_folder_and_round_trips(users, tmp_path):
    assert users.read_memory("local") == ""
    users.append_memory("local", "The user wants CSV outputs with a header row.")
    text = users.read_memory("local")
    assert text.startswith("# Assistant memory (app-wide)")
    assert "- 20" in text and "CSV outputs" in text
    assert (tmp_path / "config" / "users" / "local" / "assistant-memory.md").is_file()
    assert not (tmp_path / "config" / "assistant-memory.md").exists()
    assert users.read_memory("ana") == ""
    removed = users.remove_memory("local", "csv outputs")
    assert removed is not None and removed.endswith(": The user wants CSV outputs with a header row.")
    assert "CSV outputs" not in users.read_memory("local")
    assert users.remove_memory("local", "never there") is None
    users.write_memory("local", "# Assistant memory (app-wide)\n\n- 2026-10-01: hand-written")
    assert users.read_memory("local").endswith("hand-written\n")


def test_a_memory_write_that_holds_a_configured_key_is_refused(users, config):
    config.save_model(entry())
    with pytest.raises(PathError) as exc:
        users.append_memory("local", f"remember {SECRET}")
    assert exc.value.code == "invalid_name" and SECRET not in exc.value.message
    with pytest.raises(PathError):
        users.write_memory("local", f"- 2026-10-01: the key is {SECRET}\n")
    assert users.read_memory("local") == ""


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_user_config_files_are_owner_only(users, tmp_path):
    users.save_settings("local", UserSettings())
    users.save_layout("local", "demo", a_layout())
    users.write_memory("local", "# m")
    folder = tmp_path / "config" / "users" / "local"
    for path in (folder / "settings.json", folder / "layouts" / "demo.json", folder / "assistant-memory.md"):
        assert path.stat().st_mode & 0o777 == 0o600, path


def test_users_and_the_users_of_a_model(users, tmp_path):
    users.save_settings("local", UserSettings(assistant_model="glm"))
    users.save_settings("ana", UserSettings(assistant_model="backup"))
    (tmp_path / "config" / "users" / "x:y").mkdir()
    (tmp_path / "config" / "users" / "stray.txt").write_text("x", encoding="utf-8")
    assert users.users() == ["ana", "local"]
    assert users.users_of_model("glm") == ["local"]
    assert users.users_of_model("ghost") == []


def test_a_user_whose_settings_do_not_parse_is_skipped_by_the_model_check(users, tmp_path):
    users.save_settings("local", UserSettings(assistant_model="glm"))
    broken = tmp_path / "config" / "users" / "broken"
    broken.mkdir()
    (broken / "settings.json").write_text("{", encoding="utf-8")
    assert users.users_of_model("glm") == ["local"]


def test_renaming_a_project_moves_its_pin_and_its_layout(users):
    users.save_settings("local", UserSettings(pins=["a", "old", "b"]))
    users.save_layout("local", "old", a_layout())
    users.save_settings("ana", UserSettings(pins=["new", "old"]))
    users.rename_project("old", "new")
    assert users.settings("local").pins == ["a", "new", "b"]
    assert users.settings("ana").pins == ["new"]
    assert users.layout("local", "new") == a_layout()
    assert users.layout("local", "old") is None


def test_forgetting_a_project_unpins_it_and_deletes_its_layout(users):
    users.save_settings("local", UserSettings(pins=["a", "gone"]))
    users.save_layout("local", "gone", a_layout())
    users.forget_project("gone")
    assert users.settings("local").pins == ["a"]
    assert users.layout("local", "gone") is None
```

`backend/tests/test_me_api.py` (new):

```python
"""Phase 9 Task 2: the /me routes — the user's settings, pins, layouts and
app-wide memory, keyed by the author id (`local` until Phase 10)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app

KEY = "sk-me-api-must-never-land-0001"


@pytest.fixture
async def http(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        yield client


def model(label: str) -> dict:
    return {"label": label, "base_url": "http://mock", "model": "fake-1", "api_key": f"{KEY}-{label}"}


async def test_settings_have_defaults_and_a_patch_keeps_what_it_does_not_send(http):
    assert (await http.get("/api/me/settings")).json() == {
        "version": 1,
        "appearance": {"theme": "auto", "accent": "blue", "text_size": "default"},
        "assistant_model": None,
        "pins": [],
    }
    await http.post("/api/config/models", json=model("glm"))
    chosen = await http.patch("/api/me/settings", json={"assistant_model": "glm"})
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["assistant_model"] == "glm"
    themed = await http.patch(
        "/api/me/settings", json={"appearance": {"theme": "dark", "accent": "pink", "text_size": "larger"}}
    )
    assert themed.json()["assistant_model"] == "glm"
    assert themed.json()["appearance"] == {"theme": "dark", "accent": "pink", "text_size": "larger"}
    cleared = await http.patch("/api/me/settings", json={"assistant_model": None})
    assert cleared.json()["assistant_model"] is None
    assert cleared.json()["appearance"]["theme"] == "dark"


async def test_an_unknown_model_or_a_bad_appearance_is_refused(http):
    unknown = await http.patch("/api/me/settings", json={"assistant_model": "ghost"})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "not_found"
    bad = await http.patch("/api/me/settings", json={"appearance": {"accent": "neon"}})
    assert bad.status_code == 422
    assert (await http.get("/api/me/settings")).json()["assistant_model"] is None


async def test_a_corrupt_settings_file_is_a_named_error_on_every_route_that_reads_it(http, tmp_path):
    """RF4: a hand-edited settings.json that does not parse."""
    folder = tmp_path / "config" / "users" / "local"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_text("{", encoding="utf-8")
    for response in (
        await http.get("/api/me/settings"),
        await http.patch("/api/me/settings", json={"assistant_model": None}),
        await http.put("/api/me/pins/demo"),
    ):
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "invalid_config"
        assert "config/users/local/settings.json" in response.json()["error"]["message"]
    assert (folder / "settings.json").read_text(encoding="utf-8") == "{"


async def test_pins_keep_their_order_and_pinning_twice_changes_nothing(http):
    await http.post("/api/projects", json={"name": "beta"})
    await http.put("/api/me/pins/beta")
    await http.put("/api/me/pins/demo")
    again = await http.put("/api/me/pins/beta")
    assert again.status_code == 200 and again.json()["pins"] == ["beta", "demo"]
    unpinned = await http.delete("/api/me/pins/beta")
    assert unpinned.json()["pins"] == ["demo"]
    assert (await http.delete("/api/me/pins/beta")).json()["pins"] == ["demo"]
    ghost = await http.put("/api/me/pins/ghost")
    assert ghost.status_code == 404 and ghost.json()["error"]["code"] == "not_found"


async def test_a_layout_round_trips_and_a_corrupt_one_reads_as_none(http, tmp_path):
    """RF4: the bad layout gives `layout: null` and a 200, so the shell opens
    the default layout instead of an error."""
    assert (await http.get("/api/me/layouts/demo")).json() == {"layout": None}
    body = {"dockview": {"grid": {"root": {"type": "branch"}}, "panels": {}}, "palette": "expanded"}
    assert (await http.put("/api/me/layouts/demo", json=body)).status_code == 204
    assert (await http.get("/api/me/layouts/demo")).json() == {"layout": body}
    path = tmp_path / "config" / "users" / "local" / "layouts" / "demo.json"
    path.write_text("{broken", encoding="utf-8")
    broken = await http.get("/api/me/layouts/demo")
    assert broken.status_code == 200 and broken.json() == {"layout": None}
    assert (await http.delete("/api/me/layouts/demo")).status_code == 204
    assert not path.exists()
    assert (await http.get("/api/me/layouts/ghost")).status_code == 404
    assert (await http.put("/api/me/layouts/ghost", json=body)).status_code == 404


async def test_a_layout_over_the_cap_is_refused(http, tmp_path):
    big = {"dockview": {"blob": "x" * 70_000}, "palette": "collapsed"}
    refused = await http.put("/api/me/layouts/demo", json=big)
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "layout_too_large"
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "demo.json").exists()


async def test_the_memory_routes_round_trip_and_refuse_a_key(http, tmp_path):
    assert (await http.get("/api/me/memory")).json() == {"text": ""}
    saved = await http.put("/api/me/memory", json={"text": "# Assistant memory (app-wide)\n\n- 2026-10-01: hi\n"})
    assert saved.status_code == 200 and "hi" in saved.json()["text"]
    assert (tmp_path / "config" / "users" / "local" / "assistant-memory.md").is_file()
    assert not (tmp_path / "config" / "assistant-memory.md").exists()
    await http.post("/api/config/models", json=model("m"))
    refused = await http.put("/api/me/memory", json={"text": f"- 2026-10-01: the key is {KEY}-m\n"})
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "invalid_name"
    assert f"{KEY}-m" not in refused.text
    assert f"{KEY}-m" not in (await http.get("/api/me/memory")).json()["text"]


async def test_renaming_and_deleting_a_project_move_and_drop_its_pin_and_layout(http, tmp_path):
    layout = {"dockview": {}, "palette": "collapsed"}
    await http.put("/api/me/pins/demo")
    await http.put("/api/me/layouts/demo", json=layout)
    renamed = await http.patch("/api/projects/demo", json={"name": "renamed"})
    assert renamed.status_code == 200, renamed.text
    assert (await http.get("/api/me/settings")).json()["pins"] == ["renamed"]
    assert (await http.get("/api/me/layouts/renamed")).json() == {"layout": layout}
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "demo.json").exists()
    assert (await http.delete("/api/projects/renamed")).status_code == 204
    assert (await http.get("/api/me/settings")).json()["pins"] == []
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "renamed.json").exists()


async def test_app_settings_carry_no_assistant_model_and_config_memory_is_gone(http):
    assert "assistant_model" not in (await http.get("/api/config/app")).json()
    paths = (await http.get("/openapi.json")).json()["paths"]
    assert "/api/config/memory" not in paths
    assert {"/api/me/settings", "/api/me/memory"} <= set(paths)
```

`backend/tests/test_config_api.py`: replace `test_the_assistant_model_counts_as_a_use` (lines 214-225) with RF5:

```python
async def test_deleting_a_users_assistant_model_asks_for_a_replacement_and_moves_the_user(app_and_mock):
    """RF5 (R2): the Assistant's model is a setting of each user. A delete
    names every user who uses it; with a replacement, their setting changes."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/config/models", json=model_body(label="backup"))
        chosen = await http.patch("/api/me/settings", json={"assistant_model": "glm"})
        assert chosen.status_code == 200, chosen.text
        refused = await http.delete("/api/config/models/glm")
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "model_in_use"
        assert "the Assistant's model of local" in refused.json()["error"]["detail"]
        deleted = await http.delete("/api/config/models/glm", params={"replacement": "backup"})
        assert deleted.status_code == 204
        settings = (await http.get("/api/me/settings")).json()
        labels = [m["label"] for m in (await http.get("/api/config/models")).json()["models"]]
    assert settings["assistant_model"] == "backup"
    assert labels == ["backup"]
```

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_user_config.py tests/test_me_api.py tests/test_config_api.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.user_config'` while `test_user_config.py` is collected; the `/api/me/...` calls in `test_me_api.py` and the RF5 test get 404.

- [ ] **Step 3: Implement the store** *(security-expert reviews this step)*

`backend/wocai/store/user_config.py` (new):

```python
"""Per-user config (Phase 9, R1): the settings, the panel layouts and the
app-wide Assistant memory of one user, in `config/users/<user>/`.

Config, not project state, for the reasons `ConfigStore` gives: no history
entry, never in a project folder, so nothing here is undoable. The user id
is `current_author().id` — `local` until Phase 10 makes it the email. Each
file is written with `_write_atomic` (owner-only; a temp file, then a
rename). Each path is checked with `validate_segment` and
`resolve_in_project` before it is used.
"""

from __future__ import annotations

import logging
import os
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
        layout file moves with it."""
        validate_project_id(old)
        validate_project_id(new)
        for user in self.users():
            self._repin(user, old, new)
            source = self._layout_path(user, old)
            if source.is_file():
                os.replace(source, self._layout_path(user, new))

    def forget_project(self, project: str) -> None:
        """Every user: unpin `project` and delete its layout."""
        validate_project_id(project)
        for user in self.users():
            self._repin(user, project, None)
            self.delete_layout(user, project)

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
```

`backend/wocai/store/config.py`:
- Line 5: delete `from datetime import datetime, timezone` (only `append_memory` used it).
- Line 15: delete `MEMORY_FILE = "assistant-memory.md"`. `MEMORY_HEADING_APP`, `MEMORY_FACT_CAP`, `memory_line`, `remove_fact` and `contains_secret` stay.
- Lines 140-143, the new `AppSettings`:

```python
class AppSettings(BaseModel):
    """Settings shared by all users (SPEC §9). The Assistant's model is a
    setting of each user (`UserSettings.assistant_model`, R2)."""

    version: int = 1
    defaults: Defaults = Field(default_factory=Defaults)
```

- Lines 287-309: delete the section "the Assistant's app-wide memory (TASK-048)" (`read_memory`, `write_memory`, `append_memory`, `remove_memory`).
- Lines 352-354: delete `_refuse_secret` (it moved to `UserConfigStore`).

- [ ] **Step 4: Implement the routes and the callers** *(security-expert reviews `api/me.py`)*

`backend/wocai/api/deps.py`: add the import `from wocai.store.user_config import UserConfigStore` and, after `get_config`:

```python
def get_user_config(request: Request) -> UserConfigStore:
    """The per-user config store (R1). A route keys it with `author.id`
    from `current_author()`, never with an id the client sends."""
    return request.app.state.user_config
```

`backend/wocai/api/me.py` (new):

```python
"""The signed-in user's own settings (Phase 9, R1, R24): appearance, the
Assistant's model, pins, panel layouts and the app-wide Assistant memory.
Every route is keyed by `author.id` from `current_author()`; no route takes
a user id from the client."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import current_author, get_config, get_store, get_user_config
from wocai.store.author import Author
from wocai.store.config import ConfigStore
from wocai.store.paths import validate_project_id
from wocai.store.store import ProjectStore
from wocai.store.user_config import Appearance, ProjectLayout, UserConfigStore, UserSettings

router = APIRouter()


class UserSettingsPatch(BaseModel):
    """An absent field keeps the stored value. `appearance` is replaced
    whole. `assistant_model` sent as null clears it (`model_fields_set`,
    the `context_window` rule)."""

    appearance: Appearance | None = None
    assistant_model: str | None = None


class LayoutView(BaseModel):
    layout: ProjectLayout | None
    """None: no layout is kept, or the kept file is not valid. The shell
    then opens the default layout (RF4)."""


class MemoryText(BaseModel):
    text: str


@router.get("/me/settings")
async def read_my_settings(
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    return user_config.settings(author.id)


@router.patch("/me/settings")
async def patch_my_settings(
    body: UserSettingsPatch,
    user_config: UserConfigStore = Depends(get_user_config),
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    current = user_config.settings(author.id)
    update: dict = {}
    if body.appearance is not None:
        update["appearance"] = body.appearance
    if "assistant_model" in body.model_fields_set:
        if body.assistant_model is not None:
            config.entry(body.assistant_model)  # 404 rather than a dangling label
        update["assistant_model"] = body.assistant_model
    saved = current.model_copy(update=update)
    user_config.save_settings(author.id, saved)
    return saved


@router.put("/me/pins/{project_id}")
async def pin_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    """Pinning twice changes nothing; a new pin goes last."""
    store.project_root(project_id)  # 404 for a project that does not exist
    current = user_config.settings(author.id)
    if project_id in current.pins:
        return current
    saved = current.model_copy(update={"pins": [*current.pins, project_id]})
    user_config.save_settings(author.id, saved)
    return saved


@router.delete("/me/pins/{project_id}")
async def unpin_project(
    project_id: str,
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    """No 404 for a project that is gone: its pin can still be removed."""
    validate_project_id(project_id)
    current = user_config.settings(author.id)
    if project_id not in current.pins:
        return current
    saved = current.model_copy(update={"pins": [pin for pin in current.pins if pin != project_id]})
    user_config.save_settings(author.id, saved)
    return saved


@router.get("/me/layouts/{project_id}")
async def read_my_layout(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> LayoutView:
    store.project_root(project_id)
    return LayoutView(layout=user_config.layout(author.id, project_id))


@router.put("/me/layouts/{project_id}", status_code=204)
async def write_my_layout(
    project_id: str,
    body: ProjectLayout,
    store: ProjectStore = Depends(get_store),
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> Response:
    store.project_root(project_id)
    user_config.save_layout(author.id, project_id, body)
    return Response(status_code=204)


@router.delete("/me/layouts/{project_id}", status_code=204)
async def delete_my_layout(
    project_id: str,
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> Response:
    """Reset layout (R1): the next GET gives `layout: null`."""
    user_config.delete_layout(author.id, project_id)
    return Response(status_code=204)


@router.get("/me/memory")
async def read_my_memory(
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> MemoryText:
    return MemoryText(text=user_config.read_memory(author.id))


@router.put("/me/memory")
async def write_my_memory(
    body: MemoryText,
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> MemoryText:
    user_config.write_memory(author.id, body.text)
    return MemoryText(text=user_config.read_memory(author.id))
```

`backend/wocai/api/__init__.py`: add `me` to the import list (alphabetical, after `history`) and `router.include_router(me.router)` after `router.include_router(config.router)`.

`backend/wocai/api/config.py`:
- Imports: `from wocai.api.deps import current_author, get_config, get_models, get_store, get_user_config` and `from wocai.store.user_config import UserConfigStore`.
- The new `delete_model` (lines 122-157):

```python
@router.delete("/config/models/{label}", status_code=204)
async def delete_model(
    label: str,
    replacement: str | None = None,
    config: ConfigStore = Depends(get_config),
    user_config: UserConfigStore = Depends(get_user_config),
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> Response:
    config.entry(label)  # 404 before anything else if it does not exist
    agents = store.agents_using_model(label)
    assistant_users = user_config.users_of_model(label)

    if (agents or assistant_users) and replacement is None:
        detail = ", ".join(
            [*agents, *(f"the Assistant's model of {user}" for user in assistant_users)]
        )
        raise PathError(
            "model_in_use", f"{label!r} is still in use — choose a replacement model"
        ).with_detail(detail)

    if replacement is not None:
        if replacement == label:
            raise PathError("invalid_name", "The replacement must be a different model")
        config.entry(replacement)  # 404 if the replacement is not real
        for agent in agents:
            project_id, slug = agent.split("/", 1)
            # Only the model: the budgets and the output template stay as
            # the file holds them.
            await store.apply(
                UpdateAgentSettings(project=project_id, agent=slug, model=replacement), author
            )
        for user in assistant_users:
            # R2, RF5: each user's Assistant moves to the replacement, as
            # each agent does.
            current = user_config.settings(user)
            user_config.save_settings(user, current.model_copy(update={"assistant_model": replacement}))

    config.delete_model(label)
    return Response(status_code=204)
```

- The new `write_app_settings` (lines 180-189):

```python
@router.put("/config/app")
async def write_app_settings(
    body: AppSettings,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> AppSettings:
    config.save_app_settings(body)
    return config.app_settings()
```

- Delete lines 192-208 (`MemoryText`, `GET /config/memory`, `PUT /config/memory`). `MemoryText` is now in `api/me.py`.

`backend/wocai/api/projects.py`: import `get_user_config` and `UserConfigStore`. The rename route gets `user_config: UserConfigStore = Depends(get_user_config)` and, in the `if result.project_id != project_id:` block after `await environments.forget(old_root)`: `user_config.rename_project(project_id, result.project_id)`. The delete route gets the same dependency and, after `await environments.forget(root)`: `user_config.forget_project(project_id)`. Add to each docstring: "The users' pins and layouts of the project follow it (R1)."

`backend/wocai/main.py`:
- Import `from wocai.store.user_config import UserConfigStore`.
- In `_STATUS_FOR_CODE`, after the Phase 8C codes: `# Phase 9.` then `"invalid_config": 409,` and `"layout_too_large": 413,`.
- After `config = ConfigStore(...)` (line 116): `user_config = UserConfigStore(config)`.
- Line 214: `assistant = AssistantService(store=store, config=config, user_config=user_config, runs=runs, environments=environments, models=models, emit=on_turn_change)`.
- After `app.state.config = config` (line 252): `app.state.user_config = user_config`.

`backend/wocai/assistant/service.py`:
- Import `from wocai.store.user_config import UserConfigStore`.
- `__init__` gets the keyword `user_config: UserConfigStore` after `config`, and `self._user_config = user_config`.
- In `start`, line 123: `label = self._user_config.settings(requested_by.id).assistant_model` (the refusal message below it does not change).
- Line 152: `app_memory = self._user_config.read_memory(requested_by.id)`.
- Lines 196-204:

```python
        toolset = AssistantToolset(
            store=self._store,
            config=self._config,
            user_config=self._user_config,
            user=requested_by.id,
            runs=self._runs,
            environments=self._environments,
            project=project,
            author=author,
            redact=redact,
        )
```

`backend/wocai/assistant/tools.py`:
- Import `from wocai.store.user_config import UserConfigStore`.
- `AssistantToolset.__init__` (lines 424-444) gets `user_config: UserConfigStore` and `user: str` after `config`, stored as `self._user_config` and `self._user`. Add to the docstring: "`user` is the id of the person who sent the turn: `remember` and `forget` with scope 'app' change that user's memory."
- Line 810: `self._user_config.append_memory(self._user, fact)`.
- Line 833: `removed = self._user_config.remove_memory(self._user, needle)`.

`backend/tests/user_helpers.py` (new):

```python
"""The Assistant's model of a user, set the way `PATCH /me/settings` sets
it (R2) — for harnesses and tests that build the stores by hand."""

from __future__ import annotations

from wocai.store.config import ConfigStore
from wocai.store.user_config import UserConfigStore


def set_assistant_model(config: ConfigStore, label: str | None, user: str = "local") -> UserConfigStore:
    user_config = UserConfigStore(config)
    current = user_config.settings(user)
    user_config.save_settings(user, current.model_copy(update={"assistant_model": label}))
    return user_config
```

Callers (each found with `grep -rn "assistant_model\|read_memory\|append_memory\|remove_memory\|write_memory\|AssistantToolset(\|AssistantService(\|config/memory" backend`):
- `tests/e2e_backend.py`: line 29 drops `AppSettings` from the import; add `from tests.user_helpers import set_assistant_model`; line 75 becomes `set_assistant_model(store, "e2e-fake")`.
- `tests/phase_harness.py`: line 21 drops `AppSettings`; add the helper import; line 71 becomes `set_assistant_model(config, "fake-assistant")`.
- `tests/test_assistant_api.py`: drop `AppSettings` from the import; add the helper import; line 36 `set_assistant_model(config, "fake-assistant")`; line 85 `set_assistant_model(config, None)`.
- `tests/test_assistant_service.py`: add the helper import; line 40 `user_config = set_assistant_model(config, "fake-assistant")`; lines 56-58 pass `user_config=user_config`; line 252 `set_assistant_model(config, None)`; lines 273-275 and 321-323 `config.save_app_settings(AppSettings(defaults=Defaults(max_iterations=1)))`.
- `tests/test_undo_turn.py`: line 13 drops `AppSettings`; add the helper import; line 45 `user_config = set_assistant_model(config, "fake-assistant")`; line 51 passes `user_config=user_config`.
- `tests/test_masking_integration.py`: add `from tests.user_helpers import set_assistant_model` and `from wocai.store.user_config import UserConfigStore`; lines 283-285 become `config.save_app_settings(AppSettings(defaults=Defaults(masking=MASK_SETTINGS)))` and `set_assistant_model(config, "fake")`; lines 464-467 and 538-541 pass `user_config=UserConfigStore(config)`.
- `tests/test_assistant_authoring_tools.py:75-78` and `tests/test_assistant_canvas_tools.py:55-58`: add `user_config=UserConfigStore(config), user="local",` (import `UserConfigStore`).
- `tests/test_phase8c_assistant.py:234-238`: add `user_config=app.state.user_config, user="local",`.
- `tests/test_assistant_memory.py`: import `UserConfigStore`; the `world` fixture builds `user_config = UserConfigStore(config)`, passes `user_config=user_config, user="local"` to the toolset and returns `store, user_config, toolset, tmp_path`; the fixture-less test at lines 137-146 does the same. In the tests at lines 54, 67, 77, 91, 102, 126 and 182 the unpacked name `config` becomes `user_config`; each `config.read_memory()` (lines 71, 86, 96, 189, 198) becomes `user_config.read_memory("local")`. In `test_remember_app_never_touches_the_project` add `assert (tmp_path / "config" / "users" / "local" / "assistant-memory.md").is_file()`.
- `tests/test_config_store.py`: delete line 166; `test_app_settings_round_trip` (172-174) becomes:

```python
def test_app_settings_round_trip(config):
    config.save_app_settings(AppSettings(defaults=Defaults(max_iterations=7)))
    assert config.app_settings().defaults.max_iterations == 7
```

  (import `Defaults`); line 188's JSON loses `"assistant_model": None`; delete `test_memory_lives_beside_app_json_and_round_trips` (239-251, moved to `test_user_config.py`); in `test_config_files_are_owner_only` delete `config.write_memory("# m")` and check `("models.json", "app.json")` only; `test_a_memory_write_that_holds_a_configured_key_is_refused` (265-272) becomes:

```python
def test_contains_secret_answers_with_a_bool_only(config):
    config.save_model(entry())
    assert config.contains_secret(f"the key is {SECRET} ok") is True
    assert config.contains_secret("nothing here") is False
```

- `tests/test_api.py`: delete `test_the_app_memory_routes_round_trip_and_refuse_a_key` (570-584, moved to `test_me_api.py`); add `me` to the module import and to the tuple at lines 177-191; `MUTATING_ROUTE_COUNT = 44` (39 − `PUT /config/memory` + the six mutating `/me` routes); after line 296 in `test_every_route_is_reachable_through_http` add:

```python
        assert (await http.get("/api/me/settings")).status_code == 200
        assert (
            await http.patch("/api/me/settings", json={"appearance": {"theme": "dark"}})
        ).status_code == 200
        assert (await http.put("/api/me/pins/walk")).json()["pins"] == ["walk"]
        assert (await http.delete("/api/me/pins/walk")).json()["pins"] == []
        assert (await http.put("/api/me/layouts/walk", json={"dockview": {}})).status_code == 204
        assert (await http.get("/api/me/layouts/walk")).json() == {
            "layout": {"dockview": {}, "palette": "collapsed"}
        }
        assert (await http.delete("/api/me/layouts/walk")).status_code == 204
        assert (await http.put("/api/me/memory", json={"text": "# m\n"})).status_code == 200
        assert (await http.get("/api/me/memory")).json() == {"text": "# m\n"}
```

Check that no old name is left: `grep -rn "assistant_model" backend/wocai` must show only `user_config.py`, `api/me.py`, `assistant/prompt.py` (the prompt's own parameter) and `assistant/service.py`; `grep -rn "read_memory\|append_memory\|remove_memory\|write_memory" backend/wocai` must show only `user_config.py`, `api/me.py`, `assistant/service.py` and `assistant/tools.py`; `grep -rn "config/memory\|MEMORY_FILE" backend/wocai` shows only `user_config.py`.

- [ ] **Step 5: Regenerate the API types**

Run from the repository root:
```
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```
Expected: `openapi.json` gains the `/api/me/*` paths and `UserSettings`, `UserSettingsPatch`, `Appearance`, `ProjectLayout`, `LayoutView`; it loses `/api/config/memory` and `AppSettings.assistant_model`. `-T` keeps the output free of TTY line endings, which `test_openapi_dump.py` compares byte for byte. `cd frontend && npx vitest run src/api/generated.test.ts` → PASS. Do not edit the frontend's other files in this task: the type errors that the removed `AppSettings.assistant_model` and `/config/memory` cause (`App.tsx`, `assistant/AssistantPanel.tsx`, `settings/Settings.tsx`, `setup/setup.ts`, `setup/Setup.tsx`, `store/appStore.test.ts`, `api/client.ts` `getMemory`/`putMemory`) belong to Task 7. Name them in the task report.

- [ ] **Step 6: Run the tests**

`docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_user_config.py tests/test_me_api.py tests/test_config_api.py tests/test_config_store.py tests/test_assistant_memory.py -q` → PASS. Then the whole backend suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` → PASS.

- [ ] **Step 7: Commit**

```
git add backend/wocai/store/user_config.py backend/wocai/api/me.py backend/tests/user_helpers.py backend/tests/test_user_config.py backend/tests/test_me_api.py backend/wocai backend/tests backend/openapi.json frontend/src/api/generated.ts
git commit -m "9: per-user config store and the /me routes; the Assistant's model and memory per user

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
