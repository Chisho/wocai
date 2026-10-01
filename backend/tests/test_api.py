import asyncio
import hashlib
import json
import os
import shutil
from pathlib import Path

import httpx
import pytest
from starlette.websockets import WebSocketDisconnect

from wocai.api import files as files_module
from wocai.api.deps import current_author
from wocai.main import _STATUS_FOR_CODE, create_app
from wocai.store.canvas import Node
from wocai.store.commands import CANVAS_HANDLERS, CreateAgent


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ), app


async def test_creating_and_listing_a_project(client):
    http, _ = client
    async with http:
        created = await http.post("/api/projects", json={"name": "Demo Project"})
        assert created.status_code == 200
        assert created.json()["id"] == "demo-project"
        listed = await http.get("/api/projects")
        assert [p["id"] for p in listed.json()["projects"]] == ["demo-project"]


async def test_getting_a_project_returns_the_derived_view(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        view = (await http.get("/api/projects/demo")).json()
        assert view == {"id": "demo", "canvas": {"nodes": [], "edges": []}, "not_on_canvas": [], "not_declared": []}


async def test_creating_an_agent_returns_the_new_canvas_and_node_id(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 10, "y": 20}},
        )
        body = response.json()
        assert body["node_id"]
        types = sorted(n["type"] for n in body["project"]["canvas"]["nodes"])
        assert types == ["agent"]


@pytest.mark.parametrize(
    "body,message",
    [
        # Neither field: the pre-existing empty-patch branch, unchanged.
        ({}, "A node patch must carry a position or a path"),
        # Both fields: NodePatch must refuse rather than silently prefer one
        # (Task 15's finding — an LLM caller over-supplying fields is likely,
        # not hypothetical, once the Assistant drives this same route in
        # Phase 3; silently preferring `path` would turn an intended *move*
        # into a surprising *repoint*).
        (
            {"position": {"x": 1, "y": 2}, "path": "files/x.md"},
            "A node patch carries a position or a path, not both — say which you mean",
        ),
    ],
)
async def test_an_ambiguous_or_empty_node_patch_is_refused(client, body, message):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        agent = await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        node_id = agent.json()["node_id"]
        response = await http.patch(f"/api/projects/demo/nodes/{node_id}", json=body)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_name"
    assert response.json()["error"]["message"] == message


@pytest.mark.parametrize(
    "bad,expected_code",
    [
        # `..` is caught syntactically by validate_segment...
        ("../escape.md", "invalid_name"),
        # ...while an absolute path is refused by normalize_relpath itself.
        ("/etc/passwd", "path_outside_project"),
    ],
)
async def test_a_path_escape_attempt_returns_the_error_envelope(client, bad, expected_code):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.put(
            "/api/projects/demo/file",
            params={"path": bad},
            json={"text": "x"},
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == expected_code


async def test_writing_canvas_json_through_the_file_route_is_refused(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.put(
            "/api/projects/demo/file", params={"path": "canvas.json"}, json={"text": "{}"}
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "store_owned"


async def test_an_unknown_project_is_a_404_envelope(client):
    http, _ = client
    async with http:
        response = await http.get("/api/projects/ghost")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_dir_lists_a_folder_and_stays_inside_the_project(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post("/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
        res = await http.get("/api/projects/demo/dir", params={"path": "agents/extractor"})
        assert res.status_code == 200
        assert "agents/extractor/workflow/" in res.json()["entries"]
        # Final review, Minor 6: entries come from the normalized path, so a
        # trailing slash or the root does not yield `agents/extractor//x`
        # or `./x`.
        res = await http.get("/api/projects/demo/dir", params={"path": "agents/extractor/"})
        assert "agents/extractor/workflow/" in res.json()["entries"]
        assert not any("//" in entry for entry in res.json()["entries"])
        res = await http.get("/api/projects/demo/dir", params={"path": "."})
        assert res.status_code == 200
        assert "canvas.json" in res.json()["entries"] and "agents/" in res.json()["entries"]
        res = await http.get("/api/projects/demo/dir", params={"path": "../"})
        assert res.status_code == 400
        res = await http.get("/api/projects/demo/dir", params={"path": "agents/extractor/soul.md"})
        assert res.status_code == 404


# Every mutating route in the app. Update deliberately when routes are added —
# the count assertion below is what stops this test silently inspecting nothing.
MUTATING_ROUTE_COUNT = 46


def test_every_mutating_route_carries_the_author_dependency():
    """The team-readiness seam (SPEC §9) must be present on every write.

    Introspect the routers directly, NOT `app.routes`. FastAPI's
    `include_router` is lazy: `app.routes` holds `_IncludedRouter` wrappers
    whose `methods` is None, so a scan over it matches nothing, finds no
    offenders, and passes while proving nothing. This test was originally
    written that way and was caught only by deliberately deleting a
    `Depends(current_author)` and seeing it still pass.

    The count assertion is therefore load-bearing: it fails if this test ever
    stops seeing the real route surface.
    """
    from fastapi.routing import APIRoute

    from wocai.api import (
        assistant,
        config,
        environment,
        files,
        graph,
        history,
        me,
        objects,
        projects,
        runs,
    )

    mutating = [
        route
        for module in (projects, objects, files, graph, config, me, runs, assistant, history, environment)
        for route in module.router.routes
        if isinstance(route, APIRoute)
        and route.methods & {"POST", "PUT", "PATCH", "DELETE"}
    ]

    assert len(mutating) == MUTATING_ROUTE_COUNT, (
        f"inspected {len(mutating)} mutating routes, expected {MUTATING_ROUTE_COUNT} — "
        "either a route was added without updating this count, or this test has "
        "stopped seeing the real routes"
    )

    offenders = [
        f"{sorted(route.methods)} {route.path}"
        for route in mutating
        if current_author not in [d.call for d in route.dependant.dependencies]
    ]
    assert offenders == []


async def test_a_mutation_broadcasts_a_canvas_changed_event(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        # The create sync sends its own events: wait for its end first.
        await app.state.environments.wait_idle("demo")
        queue = app.state.hub.subscribe("demo")
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
    event = queue.get_nowait()
    assert event["type"] == "canvas.changed"
    assert event["seq"] >= 1
    assert event["author"] == {"kind": "user", "id": "local"}
    assert len(event["payload"]["canvas"]["nodes"]) == 1


async def test_every_route_is_reachable_through_http(client):
    """Call every route through the real HTTP layer, once.

    The store-command tests cover behaviour thoroughly. This covers the *wiring*
    the store tests cannot see: path spelling, path-parameter binding,
    request-body field names, response envelope, dependency resolution.

    That gap is not hypothetical — it is exactly how /ws shipped broken. Its hub
    was well tested via `app.state.hub.subscribe(...)`, the endpoint itself was
    never called, and it raised on every connection while the suite stayed green.
    A route that is only ever tested as a command is a route nobody has run.
    """
    http, app = client
    async with http:
        assert (await http.post("/api/projects", json={"name": "walk"})).status_code == 200

        agent = await http.post(
            "/api/projects/walk/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        assert agent.status_code == 200, agent.text
        agent_node_id = agent.json()["node_id"]

        for name in ("extract", "classify"):
            created = await http.post(
                "/api/projects/walk/agents/extractor/stages", json={"name": name}
            )
            assert created.status_code == 200, created.text

        assert (
            await http.post(
                "/api/projects/walk/agents/extractor/stages/reorder",
                json={"order": ["20-classify", "10-extract"]},
            )
        ).status_code == 200
        assert (
            await http.patch(
                "/api/projects/walk/agents/extractor/stages/10-classify",
                json={"name": "sorted"},
            )
        ).status_code == 200
        assert (
            await http.delete("/api/projects/walk/agents/extractor/stages/20-extract")
        ).status_code == 200

        script = await http.post(
            "/api/projects/walk/scripts",
            json={
                "owner": "agents/extractor/workflow/10-sorted/scripts",
                "name": "parse",
                "position": {"x": 0, "y": 0},
            },
        )
        assert script.status_code == 200, script.text
        script_node_id = script.json()["node_id"]
        template = await http.patch(
            "/api/projects/walk/agents/extractor/settings",
            json={"outputs": [{"name": "report.md", "description": "The report."}]},
        )
        assert template.status_code == 200, template.text
        output_node_id = f"out:{agent_node_id}:report.md"
        docked = {n["id"]: n for n in template.json()["project"]["canvas"]["nodes"]}
        assert docked[output_node_id]["status"] == "placeholder"
        pinned = await http.post(
            "/api/projects/walk/outputs/pin",
            json={"node_id": output_node_id, "run_id": None},
        )
        assert pinned.status_code == 200, pinned.text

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

        imported = await http.post(
            "/api/projects/walk/files",
            data={"x": "10", "y": "20"},
            files={"uploads": ("dropped.txt", b"hello", "text/plain")},
        )
        assert imported.status_code == 200, imported.text
        input_node_id = next(
            n["id"] for n in imported.json()["project"]["canvas"]["nodes"] if n["type"] == "input"
        )
        moved = await http.post(
            "/api/projects/walk/move", json={"path": "files/dropped.txt", "to": "files/moved.txt"}
        )
        assert moved.status_code == 200, moved.text
        assert (
            await http.post("/api/projects/walk/move", json={"path": "files/moved.txt", "to": "files/dropped.txt"})
        ).status_code == 200
        assert (await http.post("/api/projects", json={"name": "source"})).status_code == 200
        await app.state.environments.wait_idle("source")
        assert (
            await http.put("/api/projects/source/file", params={"path": "files/s.txt"}, json={"text": "s"})
        ).status_code == 200
        imported_from = await http.post(
            "/api/projects/walk/import",
            json={"source": "source", "paths": ["files/s.txt"], "into": "files"},
        )
        assert imported_from.status_code == 200, imported_from.text

        read = await http.get("/api/projects/walk/file", params={"path": "files/dropped.txt"})
        assert read.status_code == 200 and read.json()["text"] == "hello"
        assert (
            await http.put(
                "/api/projects/walk/file",
                params={"path": "agents/extractor/soul.md"},
                json={"text": "# rewritten"},
            )
        ).status_code == 200

        edge = await http.post(
            "/api/projects/walk/edges",
            json={"source": input_node_id, "target": agent_node_id, "type": "data_in"},
        )
        assert edge.status_code == 200, edge.text
        edge_id = edge.json()["project"]["canvas"]["edges"][0]["id"]
        # BUG-013: the new edge's id in its own field, never under node_id.
        assert edge.json()["edge_id"] == edge_id and edge.json()["node_id"] is None
        assert (await http.delete(f"/api/projects/walk/edges/{edge_id}")).status_code == 200

        assert (
            await http.patch(
                f"/api/projects/walk/nodes/{input_node_id}",
                json={"position": {"x": 99, "y": 99}},
            )
        ).status_code == 200
        assert (
            await http.delete(f"/api/projects/walk/nodes/{script_node_id}")
        ).status_code == 200
        assert (
            await http.delete("/api/projects/walk/file", params={"path": "files/dropped.txt"})
        ).status_code == 200

        # The environment (Phase 8C): the create sync must end first, as a
        # script run and a rename are refused while it runs.
        await app.state.environments.wait_idle("walk")
        environment = await http.get("/api/projects/walk/environment")
        assert environment.status_code == 200 and environment.json()["state"] == "ready"
        log_name = environment.json()["logs"][0]["name"]
        synced = await http.post("/api/projects/walk/environment/sync", json={"update": False})
        assert synced.status_code == 200 and synced.json()["state"] == "syncing"
        await app.state.environments.wait_idle("walk")
        assert (
            await http.delete(f"/api/projects/walk/environment/logs/{log_name}")
        ).status_code == 200
        assert (
            await http.put(
                "/api/projects/walk/file",
                params={"path": "agents/extractor/workspace/w.py"},
                json={"text": "print('walk')\n"},
            )
        ).status_code == 200
        script_run = await http.post(
            "/api/projects/walk/agents/extractor/script-runs",
            json={"path": "agents/extractor/workspace/w.py"},
        )
        assert script_run.status_code == 200, script_run.text
        await asyncio.gather(*list(app.state.runs._tasks.values()))

        assert (
            await http.patch("/api/projects/walk/agents/extractor", json={"name": "puller"})
        ).status_code == 200
        assert (await http.delete("/api/projects/walk/agents/puller")).status_code == 200

        renamed = await http.patch("/api/projects/walk", json={"name": "walked"})
        assert renamed.status_code == 200 and renamed.json()["id"] == "walked"
        assert (await http.delete("/api/projects/walked")).status_code == 204


def test_the_websocket_endpoint_delivers_canvas_events(tmp_path, monkeypatch):
    """Connect through the real /ws route, not by subscribing to the hub directly.

    The two tests above reach the hub via `app.state.hub.subscribe(...)`, which
    bypasses the endpoint entirely. That is why they stayed green while /ws
    raised on every single connection: its dependency asked for a `Request`,
    which does not exist in a WebSocket scope. A transport needs at least one
    test that actually uses the transport.
    """
    from fastapi.testclient import TestClient

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()

    app = create_app()
    with TestClient(app) as client:
        client.post("/api/projects", json={"name": "demo"})
        # The create sync sends its own events: wait for its end first.
        client.portal.call(app.state.environments.wait_idle, "demo")
        with client.websocket_connect("/ws?project=demo") as socket:
            client.post(
                "/api/projects/demo/agents",
                json={"name": "extractor", "position": {"x": 0, "y": 0}},
            )
            event = socket.receive_json()

    assert event["type"] == "canvas.changed"
    assert event["seq"] >= 1
    assert len(event["payload"]["canvas"]["nodes"]) == 1


async def test_sequence_numbers_increase_per_project(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        queue = app.state.hub.subscribe("demo")
        for name in ("a", "b"):
            await http.post(
                "/api/projects/demo/agents",
                json={"name": name, "position": {"x": 0, "y": 0}},
            )
    seqs = [queue.get_nowait()["seq"] for _ in range(queue.qsize())]
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == len(seqs)


async def test_the_canvas_temp_name_cannot_be_taken_over_and_brick_the_project(client):
    """One request used to make a project permanently unwritable.

    `.canvas.json.tmp` was not store-owned, so PUT /file created a *directory*
    at the name write_canvas renames onto canvas.json. From then on every
    mutation failed while reads kept working — a project that looks healthy in
    the UI and silently accepts nothing, recoverable only by hand on disk.
    """
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        refused = await http.put(
            "/api/projects/demo/file?path=.canvas.json.tmp/x.md", json={"text": "hi"}
        )
        assert refused.status_code == 400
        assert refused.json()["error"]["code"] == "store_owned"
        # The project is still mutable: the bug's real damage was everything after.
        after = await http.post(
            "/api/projects/demo/agents", json={"name": "later", "position": {"x": 0, "y": 0}}
        )
        assert after.status_code == 200


async def test_a_vanished_canvas_json_reports_the_path_not_a_bare_500(client, tmp_path):
    """A project folder is a bind mount a human is invited to edit (SPEC §3), so
    this is an ordinary user action, not a server bug. Untranslated it reached
    the client as text/plain "Internal Server Error"."""
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        (tmp_path / "projects" / "demo" / "canvas.json").unlink()
        response = await http.get("/api/projects/demo")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "demo/canvas.json" in error["message"]


async def test_a_corrupt_canvas_json_reports_which_file_is_unreadable(client, tmp_path):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        (tmp_path / "projects" / "demo" / "canvas.json").write_text("{not json", "utf-8")
        response = await http.get("/api/projects/demo")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert "canvas.json" in response.json()["error"]["message"]


async def test_a_files_folder_deleted_mid_import_reports_the_path(client, tmp_path):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        shutil.rmtree(tmp_path / "projects" / "demo" / "files")
        response = await http.post(
            "/api/projects/demo/files",
            data={"x": "0", "y": "0"},
            files={"uploads": ("a.md", b"x", "text/markdown")},
        )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert "files/a.md" in response.json()["error"]["message"]


async def test_writing_over_a_folder_is_a_named_conflict_not_a_500(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.put("/api/projects/demo/file?path=files", json={"text": "x"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "name_conflict"
    assert "files" in response.json()["error"]["message"]


@pytest.mark.parametrize("bad", ["../../etc", "..", "no/such", ""])
def test_the_websocket_refuses_an_invalid_project_id(tmp_path, monkeypatch, bad):
    """hub._subscribers is a defaultdict keyed on this string, so an unvalidated
    one mints a subscription bucket for a project that cannot exist. Every HTTP
    route validates at the boundary; this was the one route that did not."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/ws?project={bad}"):
                pass
    assert dict(app.state.hub._subscribers) == {}


async def test_an_over_long_assembled_path_is_a_typed_error_not_a_500(client):
    """The 255-char bound is per segment; nothing bounds the assembled path.

    A typed boundary is the general answer, and it has to be: the errno differs
    by platform, and a Windows host with long paths enabled accepts it outright.
    What matters is that where the filesystem does refuse, the refusal arrives
    as the JSON envelope with a code from the vocabulary rather than as
    text/plain "Internal Server Error".
    """
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        deep = "/".join(["a" * 250] * 20)
        response = await http.put(f"/api/projects/demo/file?path={deep}", json={"text": "x"})
    if response.status_code == 200:
        pytest.skip("this filesystem accepts the path; the container run covers this")
    assert response.status_code in (400, 404, 409)
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["error"]["code"] in _STATUS_FOR_CODE


async def test_a_bug_inside_a_handler_is_a_500_not_a_404_about_the_users_file(
    client, monkeypatch
):
    """A server bug must stay a server bug, not be laundered into user-blaming.

    An app-wide pydantic ValidationError handler used to catch every model
    error anywhere and report it as `not_found: canvas.json is not valid canvas
    data` — so a coding mistake in a handler arrived at the client as a tidy
    404 accusing the user's file. That is worse than a 500, because a 500 is
    honest. Disk data is now translated where it is parsed (read_canvas), and a
    ValidationError raised anywhere else is what it actually is: a bug.
    """
    _, app = client

    def broken_handler(root, canvas, cmd):
        Node(id="n1", type="not_a_real_type", path="files/a.md")  # deliberate bug
        raise AssertionError("unreachable")

    monkeypatch.setitem(CANVAS_HANDLERS, CreateAgent, broken_handler)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
    assert response.status_code == 500
    assert "canvas.json" not in response.text


# -- D8a: the stale-save guard and the raw-file route -----------------------


async def test_get_file_returns_the_files_sha(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.put(
            "/api/projects/demo/file", params={"path": "files/a.md"}, json={"text": "hello"}
        )
        read = await http.get("/api/projects/demo/file", params={"path": "files/a.md"})
    assert read.status_code == 200
    assert read.json()["sha"] == hashlib.sha256(b"hello").hexdigest()


async def test_writing_a_file_with_a_matching_base_sha_writes(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.put(
            "/api/projects/demo/file", params={"path": "files/a.md"}, json={"text": "one"}
        )
        loaded = await http.get("/api/projects/demo/file", params={"path": "files/a.md"})
        ok = await http.put(
            "/api/projects/demo/file",
            params={"path": "files/a.md"},
            json={"text": "two", "base_sha": loaded.json()["sha"]},
        )
    assert ok.status_code == 200, ok.text


async def test_writing_a_file_with_a_stale_base_sha_is_a_conflict_envelope(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.put(
            "/api/projects/demo/file", params={"path": "files/a.md"}, json={"text": "one"}
        )
        loaded = await http.get("/api/projects/demo/file", params={"path": "files/a.md"})
        stale_sha = loaded.json()["sha"]
        # Someone else — the Assistant, a run, VS Code — writes in between.
        await http.put(
            "/api/projects/demo/file", params={"path": "files/a.md"}, json={"text": "two"}
        )
        conflict = await http.put(
            "/api/projects/demo/file",
            params={"path": "files/a.md"},
            json={"text": "three", "base_sha": stale_sha},
        )
        # Refused: what the second writer put there is still what is on disk.
        unchanged = await http.get("/api/projects/demo/file", params={"path": "files/a.md"})
    assert conflict.status_code == 409
    body = conflict.json()["error"]
    assert body["code"] == "write_conflict"
    detail = json.loads(body["detail"])
    assert detail == {"path": "files/a.md", "current_sha": hashlib.sha256(b"two").hexdigest()}
    assert unchanged.json()["text"] == "two"


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
GIF_BYTES = b"GIF89a" + b"\x00" * 16
WEBP_BYTES = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 16


@pytest.mark.parametrize(
    "name,content,content_type",
    [
        ("pic.png", PNG_BYTES, "image/png"),
        ("pic.jpg", JPEG_BYTES, "image/jpeg"),
        ("pic.gif", GIF_BYTES, "image/gif"),
        ("pic.webp", WEBP_BYTES, "image/webp"),
    ],
)
async def test_the_raw_route_serves_each_allowed_type_by_its_magic_bytes(
    client, name, content, content_type
):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        imported = await http.post(
            "/api/projects/demo/files",
            data={"x": "0", "y": "0"},
            files={"uploads": (name, content, "application/octet-stream")},
        )
        assert imported.status_code == 200, imported.text
        raw = await http.get("/api/projects/demo/raw", params={"path": f"files/{name}"})
    assert raw.status_code == 200
    assert raw.headers["content-type"] == content_type
    assert raw.content == content
    assert raw.headers["x-content-type-options"] == "nosniff"
    assert raw.headers["content-security-policy"] == "sandbox"
    assert raw.headers["cross-origin-resource-policy"] == "same-site"
    assert "cache-control" in raw.headers


async def test_the_raw_route_refuses_a_mislabeled_svg(client):
    """A `.png`-named SVG must be refused: the route sniffs bytes, never the
    extension nor the upload's own Content-Type — SVG is never served."""
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        svg = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
        imported = await http.post(
            "/api/projects/demo/files",
            data={"x": "0", "y": "0"},
            files={"uploads": ("fake.png", svg, "image/svg+xml")},
        )
        assert imported.status_code == 200, imported.text
        raw = await http.get("/api/projects/demo/raw", params={"path": "files/fake.png"})
    assert raw.status_code == 415
    assert raw.json()["error"]["code"] == "unsupported_media_type"


async def test_the_raw_route_refuses_a_text_file(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.put(
            "/api/projects/demo/file", params={"path": "files/notes.txt"}, json={"text": "hello"}
        )
        raw = await http.get("/api/projects/demo/raw", params={"path": "files/notes.txt"})
    assert raw.status_code == 415
    assert raw.json()["error"]["code"] == "unsupported_media_type"


@pytest.mark.parametrize(
    "bad,expected_code",
    [
        ("../escape.png", "invalid_name"),
        ("/etc/passwd", "path_outside_project"),
    ],
)
async def test_the_raw_route_refuses_a_path_escape_attempt(client, bad, expected_code):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        raw = await http.get("/api/projects/demo/raw", params={"path": bad})
    assert raw.status_code == 400
    assert raw.json()["error"]["code"] == expected_code


async def test_the_raw_route_refuses_a_symlink_that_escapes_the_project(client, tmp_path):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        outside = tmp_path / "outside.png"
        outside.write_bytes(PNG_BYTES)
        root = app.state.store.project_root("demo")
        try:
            os.symlink(outside, root / "files" / "link.png")
        except (OSError, NotImplementedError):
            pytest.skip("symlinks not permitted on this host; the container run covers this")
        raw = await http.get("/api/projects/demo/raw", params={"path": "files/link.png"})
    assert raw.status_code == 400
    assert raw.json()["error"]["code"] == "path_outside_project"


async def test_the_raw_route_refuses_a_file_over_the_size_cap(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(files_module, "RAW_FILE_MAX_BYTES", 8)
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        imported = await http.post(
            "/api/projects/demo/files",
            data={"x": "0", "y": "0"},
            files={"uploads": ("big.png", PNG_BYTES, "application/octet-stream")},
        )
        assert imported.status_code == 200, imported.text
        raw = await http.get("/api/projects/demo/raw", params={"path": "files/big.png"})
    assert raw.status_code == 413
    assert raw.json()["error"]["code"] == "file_too_large"


async def test_the_file_route_refuses_a_key_in_the_project_memory_file(client):
    """Security M2b: the drawer's project tab writes through PUT /file, which
    the store's own guard cannot cover. Any other path is not checked."""
    http, app = client
    secret = "sk-file-route-must-not-land"
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/config/models",
            json={"label": "m", "base_url": "http://mock", "model": "fake-1", "api_key": secret},
        )
        refused = await http.put(
            "/api/projects/demo/file",
            params={"path": "assistant/memory.md"},
            json={"text": f"# m\n\n- 2026-09-18: {secret}\n"},
        )
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "invalid_name"
        assert secret not in refused.text
        assert (await http.get("/api/projects/demo/file", params={"path": "assistant/memory.md"})).status_code == 404
        # The route's guard folds case like every other check of that path,
        # so the two spellings give the same refusal (the store would refuse
        # the upper-case spelling as store-owned anyway).
        folded = await http.put(
            "/api/projects/demo/file",
            params={"path": "Assistant/MEMORY.md"},
            json={"text": f"- 2026-09-18: {secret}"},
        )
        assert folded.status_code == 400 and folded.json()["error"]["code"] == "invalid_name"
        assert secret not in folded.text
        ok = await http.put(
            "/api/projects/demo/file",
            params={"path": "assistant/memory.md"},
            json={"text": "# m\n\n- 2026-09-18: no key here\n"},
        )
        assert ok.status_code == 200, ok.text


@pytest.mark.parametrize("name", ["out/report.md", "a b#c%d.md"])
async def test_an_output_whose_name_holds_url_characters_is_pinned_over_http(client, name):
    """I-1 (Phase 6 review): the Output id carries its template name, and a
    nested name's `/` (or a `#` or `%`) cannot ride in a path segment —
    the id travels in the body instead, so every legal name pins."""
    from tests.run_fixtures import make_run

    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        agent = await http.post(
            "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        agent_node_id = agent.json()["node_id"]
        template = await http.patch(
            "/api/projects/demo/agents/extractor/settings", json={"outputs": [{"name": name}]}
        )
        assert template.status_code == 200, template.text
        await make_run(app.state.store, "r1", {name: "one"})
        await make_run(app.state.store, "r2", {name: "two"})
        node_id = f"out:{agent_node_id}:{name}"

        pinned = await http.post(
            "/api/projects/demo/outputs/pin", json={"node_id": node_id, "run_id": "r1"}
        )
        assert pinned.status_code == 200, pinned.text
        node = next(n for n in pinned.json()["project"]["canvas"]["nodes"] if n["id"] == node_id)
        assert node["pin"] == "r1"
        assert node["resolved_path"] == f"agents/extractor/runs/r1/{name}"

        unpinned = await http.post(
            "/api/projects/demo/outputs/pin", json={"node_id": node_id, "run_id": None}
        )
        assert unpinned.status_code == 200, unpinned.text
        node = next(n for n in unpinned.json()["project"]["canvas"]["nodes"] if n["id"] == node_id)
        assert node["pin"] is None
        assert node["resolved_path"] == f"agents/extractor/runs/r2/{name}"
