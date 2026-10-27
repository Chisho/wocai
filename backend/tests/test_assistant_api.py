"""The Assistant's routes (SPEC §6): a turn through the HTTP API, done by
the fake Copilot (copilot-local design §8.3). The `wocai` command calls a
call server whose calls run on the app's event loop."""

import asyncio
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import final, queue_runs, shell, use_fake_copilot, wocai_calls
from wocai.main import create_app
from wocai.store.author import Author
from wocai.store.commands import RecordAssistantTurn
from wocai.store.transcript import TurnRecord


@pytest.fixture
async def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    script = use_fake_copilot(
        monkeypatch, tmp_path, [[shell("wocai", "add-node", "--type", "agent", "--name", "extractor"), final("Added it.")]]
    )
    app = create_app()
    gate = tmp_path / "gate"
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    with wocai_calls(app):
        async with http:
            await http.post("/api/projects", json={"name": "demo"})
            yield http, app, script, gate
            gate.write_text("go", encoding="utf-8")
            await settle(app)


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.assistant._tasks.values()), return_exceptions=True)


def held_turn(script: Path, gate: Path) -> None:
    """The next turn waits until the test writes `gate`."""
    script.write_text('{"runs": []}', encoding="utf-8")
    queue_runs(script, [[{"wait_for": str(gate)}, final("x")]])


async def test_a_turn_starts_returns_running_and_lists_finished(client):
    http, app, _, _ = client
    started = await http.post("/api/projects/demo/assistant/turns", json={"text": "add an extractor"})
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "running" and body["user_text"] == "add an extractor"
    assert body["requested_by"] == {"kind": "user", "id": "local"}
    await settle(app)
    listed = (await http.get("/api/projects/demo/assistant/turns")).json()["turns"]
    assert [t["status"] for t in listed] == ["finished"]
    assert listed[0]["reply_text"] == "Added it."
    assert listed[0]["changes"][0]["command"] == "CreateAgent"
    assert (await http.get("/api/projects/demo")).json()["canvas"]["nodes"][0]["path"] == "agents/extractor"


async def test_a_second_turn_while_one_is_live_is_409(client):
    http, app, script, gate = client
    held_turn(script, gate)
    first = await http.post("/api/projects/demo/assistant/turns", json={"text": "one"})
    assert first.status_code == 200
    second = await http.post("/api/projects/demo/assistant/turns", json={"text": "two"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "turn_in_progress"
    gate.write_text("go", encoding="utf-8")
    await settle(app)


async def test_cancel_route(client):
    http, app, script, gate = client
    held_turn(script, gate)
    started = (await http.post("/api/projects/demo/assistant/turns", json={"text": "one"})).json()
    cancelled = await http.post(f"/api/projects/demo/assistant/turns/{started['turn_id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


async def test_an_unknown_project_is_404(client):
    http, _, _, _ = client
    response = await http.post("/api/projects/ghost/assistant/turns", json={"text": "x"})
    assert response.status_code == 404


async def test_an_attachment_is_named_in_the_prompt_and_persisted(client):
    http, app, script, _ = client
    await http.post(
        "/api/projects/demo/files",
        data={"x": 0, "y": 0},
        files={"uploads": ("source.pdf", b"%PDF", "application/pdf")},
    )
    script.write_text('{"runs": []}', encoding="utf-8")
    queue_runs(script, [[final("Looked at it.")]])
    started = await http.post(
        "/api/projects/demo/assistant/turns",
        json={"text": "please describe this", "attachments": ["files/source.pdf"]},
    )
    assert started.status_code == 200, started.text
    assert started.json()["attachments"] == ["files/source.pdf"]
    await settle(app)
    prompt = app.state.store.project_root("demo") / "assistant" / "turns" / f"{started.json()['turn_id']}.md"
    assert "## Attached files\n\n- files/source.pdf" in prompt.read_text(encoding="utf-8")
    listed = (await http.get("/api/projects/demo/assistant/turns")).json()["turns"]
    assert listed[0]["attachments"] == ["files/source.pdf"]


async def test_an_attachment_that_does_not_exist_is_a_4xx_naming_the_path(client):
    http, _, _, _ = client
    response = await http.post(
        "/api/projects/demo/assistant/turns",
        json={"text": "x", "attachments": ["files/ghost.pdf"]},
    )
    assert 400 <= response.status_code < 500
    assert "files/ghost.pdf" in response.json()["error"]["message"]


async def test_more_than_the_cap_of_attachments_is_a_4xx_naming_the_cap(client):
    from wocai.assistant.service import ATTACHMENTS_CAP

    http, _, _, _ = client
    response = await http.post(
        "/api/projects/demo/assistant/turns",
        json={"text": "x", "attachments": [f"files/f{i}.txt" for i in range(ATTACHMENTS_CAP + 1)]},
    )
    assert 400 <= response.status_code < 500
    assert str(ATTACHMENTS_CAP) in response.json()["error"]["message"]


async def test_an_attachment_that_escapes_the_project_is_a_4xx(client):
    http, _, _, _ = client
    response = await http.post(
        "/api/projects/demo/assistant/turns",
        json={"text": "x", "attachments": ["../outside.txt"]},
    )
    assert 400 <= response.status_code < 500


async def _seed_turns(app, n: int) -> list[str]:
    """`n` finished turns straight into the store (D10 Paging A8) — no need
    to run Copilot `n` times to prove the page boundaries are right."""
    store = app.state.store
    ids = [f"t{i:03d}" for i in range(n)]
    for i, turn_id in enumerate(ids):
        hh, mm = divmod(i, 60)
        stamp = f"2026-09-16T{10 + hh:02d}:{mm:02d}:00Z"
        await store.apply(
            RecordAssistantTurn(
                project="demo",
                record=TurnRecord(
                    turn_id=turn_id,
                    project="demo",
                    status="finished",
                    created_at=stamp,
                    finished_at=stamp,
                    requested_by=Author(),
                    user_text=turn_id,
                    reply_text=turn_id,
                ),
            ),
            Author(kind="assistant", id=turn_id),
        )
    return ids


async def test_a_project_with_120_turns_loads_the_newest_50_and_pages_back(client):
    http, app, _, _ = client
    ids = await _seed_turns(app, 120)

    first = await http.get("/api/projects/demo/assistant/turns")
    assert first.status_code == 200
    body = first.json()
    assert [t["turn_id"] for t in body["turns"]] == ids[70:120]
    assert body["has_more"] is True

    second = await http.get(
        "/api/projects/demo/assistant/turns", params={"before": ids[70], "limit": 50}
    )
    body2 = second.json()
    assert [t["turn_id"] for t in body2["turns"]] == ids[20:70]
    assert body2["has_more"] is True

    third = await http.get(
        "/api/projects/demo/assistant/turns", params={"before": ids[20], "limit": 50}
    )
    body3 = third.json()
    assert [t["turn_id"] for t in body3["turns"]] == ids[0:20]
    assert body3["has_more"] is False


async def test_paging_with_a_smaller_limit_and_no_before(client):
    http, app, _, _ = client
    ids = await _seed_turns(app, 5)
    response = await http.get("/api/projects/demo/assistant/turns", params={"limit": 3})
    body = response.json()
    assert [t["turn_id"] for t in body["turns"]] == ids[-3:]
    assert body["has_more"] is True


async def test_paging_an_unknown_before_id_is_404_with_a_clear_message(client):
    http, app, _, _ = client
    await _seed_turns(app, 2)
    response = await http.get(
        "/api/projects/demo/assistant/turns", params={"before": "ghost-turn"}
    )
    assert response.status_code == 404
    assert "ghost-turn" in response.json()["error"]["message"]


async def test_a_limit_outside_1_to_50_is_422(client):
    http, app, _, _ = client
    await _seed_turns(app, 2)
    too_small = await http.get("/api/projects/demo/assistant/turns", params={"limit": 0})
    too_big = await http.get("/api/projects/demo/assistant/turns", params={"limit": 51})
    assert too_small.status_code == 422
    assert too_big.status_code == 422
