import httpx

from wocai.main import create_app


async def test_health_reports_ok():
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_the_app_refuses_to_start_on_the_selector_loop(tmp_path, monkeypatch):
    """`uvicorn --reload` or `--workers` chooses the selector loop on
    Windows, which cannot start subprocesses: the start stops and says so."""
    import asyncio

    import pytest

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()

    async def start() -> None:
        async with app.router.lifespan_context(app):
            pass

    loop = asyncio.SelectorEventLoop()
    try:
        with pytest.raises(RuntimeError, match="python -m wocai") as refused:
            loop.run_until_complete(start())
    finally:
        loop.close()
    assert "--reload" in str(refused.value) and "--workers" in str(refused.value)


async def test_the_app_starts_on_the_proactor_loop(tmp_path, monkeypatch):
    import asyncio

    assert isinstance(asyncio.get_running_loop(), asyncio.ProactorEventLoop)
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with app.router.lifespan_context(app):
        pass


async def test_the_start_makes_a_projects_root_that_is_not_there(tmp_path, monkeypatch):
    """The default root (`<user home>/Wocai/projects`) is new on a machine:
    the app makes it, so the file watcher starts on the first run too."""
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "Wocai" / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    app = create_app()
    async with app.router.lifespan_context(app):
        assert (tmp_path / "Wocai" / "projects").is_dir()
