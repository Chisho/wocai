"""The worker's environment routes (Phase 8C), against the session worker and
the local wheels. No network: uv runs --offline --no-index --find-links."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from tests.worker_harness import post, post_ndjson
from wocai.worker import env
from wocai.worker.app import create_app
from wocai.worker.runner import venv_dir
from wocai.worker.schema import REQUIREMENTS_CAP_BYTES


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo"
    (root / "environment").mkdir(parents=True)
    return root


def write_in(project, text):
    (project / "environment" / "requirements.in").write_text(text, encoding="utf-8")


def sync(sock, project, mode="sync"):
    lines, result = post_ndjson(sock, "/env/sync", {"project_root": str(project), "mode": mode})
    return lines, result


def venv_of(sock, project):
    """The venv folder of a project of the session worker."""
    return venv_dir(sock.parent / "envs", project.relative_to(sock.parent).as_posix())


def site_file(sock, project, name="tinyprint/__init__.py"):
    return venv_of(sock, project) / "lib" / "python3.12" / "site-packages" / name


def refusal(sock, path, payload):
    status, body = post(sock, path, json.dumps(payload).encode())
    return status, json.loads(body)


def state(sock, project):
    status, body = post(sock, "/env/state", json.dumps({"project_root": str(project)}).encode())
    assert status == 200
    return json.loads(body)["synced"]


def test_sync_compiles_the_in_file_into_headed_pins_and_builds_the_venv(script_worker, project):
    write_in(project, "needsdep\n")
    lines, result = sync(script_worker, project)
    assert result["status"] == "ok", lines
    in_sha = hashlib.sha256(b"needsdep\n").hexdigest()
    assert result["in_sha256"] == in_sha
    assert result["pins"].startswith(f"# wocai: requirements.in sha256={in_sha}\n")
    assert "needsdep==1.0" in result["pins"] and "tinyprint==2.0" in result["pins"]
    assert result["txt_sha256"] == hashlib.sha256(result["pins"].encode()).hexdigest()
    assert state(script_worker, project) == {"requirements_sha256": result["txt_sha256"], "python": "3.12"}
    assert lines, "uv's log lines stream before the result"


def test_an_included_file_is_named_relative_to_the_environment_folder(script_worker, project):
    """uv writes the pins to its own -o file under the envs root; the
    "# via" lines must still name files as requirements.in names them."""
    (project / "environment" / "other.txt").write_text("needsdep\n", encoding="utf-8")
    write_in(project, "-r other.txt\ntinyprint\n")
    _, result = sync(script_worker, project)
    assert result["status"] == "ok"
    assert "# via -r other.txt" in result["pins"] and "#   -r requirements.in" in result["pins"]
    assert str(script_worker.parent / "envs") not in result["pins"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file with mode 000")
def test_an_in_file_the_worker_cannot_open_is_refused(script_worker, project):
    write_in(project, "tinyprint\n")
    (project / "environment" / "requirements.in").chmod(0)
    assert refusal(script_worker, "/env/sync", {"project_root": str(project), "mode": "sync"}) == (
        400, {"error": "requirements_unreadable"})


def test_comments_blank_lines_and_trailing_spaces_compile(script_worker, project):
    write_in(project, "# tables\n\ntinyprint   # printing\n")
    _, result = sync(script_worker, project)
    assert result["status"] == "ok"
    assert "tinyprint==2.0" in result["pins"]


def test_sync_with_current_pins_does_not_recompile(script_worker, project):
    write_in(project, "tinyprint==1.0\n")
    _, first = sync(script_worker, project)
    (project / "environment" / "requirements.txt").write_text(first["pins"], encoding="utf-8")
    _, second = sync(script_worker, project)
    assert second["pins"] == first["pins"]


def test_update_moves_a_pin_to_the_newest_allowed_version(script_worker, project):
    write_in(project, "tinyprint<2\n")
    _, first = sync(script_worker, project)
    assert "tinyprint==1.0" in first["pins"]
    write_in(project, "tinyprint\n")
    (project / "environment" / "requirements.txt").write_text(first["pins"], encoding="utf-8")
    _, synced = sync(script_worker, project)
    assert "tinyprint==1.0" in synced["pins"], "sync keeps a pin the new .in allows"
    _, updated = sync(script_worker, project, mode="update")
    assert "tinyprint==2.0" in updated["pins"]


def test_sync_keeps_the_pins_on_disk_and_update_moves_them(script_worker, project):
    write_in(project, "tinyprint<2\n")
    _, first = sync(script_worker, project)
    (project / "environment" / "requirements.txt").write_text(first["pins"], encoding="utf-8")
    # needsdep 1.0 needs tinyprint with no bound, so the pin 1.0 still fits.
    write_in(project, "tinyprint\nneedsdep\n")
    _, synced = sync(script_worker, project)
    assert synced["status"] == "ok"
    assert "tinyprint==1.0" in synced["pins"] and "needsdep==1.0" in synced["pins"]
    _, updated = sync(script_worker, project, mode="update")
    assert "tinyprint==2.0" in updated["pins"] and "needsdep==1.0" in updated["pins"]


def test_the_worker_never_writes_into_the_project(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    assert sorted(p.name for p in (project / "environment").iterdir()) == ["requirements.in"]


def test_an_in_file_over_the_cap_is_refused(script_worker, project):
    write_in(project, "# x\n" * (REQUIREMENTS_CAP_BYTES // 4 + 1))
    assert refusal(script_worker, "/env/sync", {"project_root": str(project), "mode": "sync"}) == (
        400, {"error": "requirements_too_large"})


def test_an_in_file_at_the_cap_is_read(script_worker, project):
    text = "tinyprint\n"
    write_in(project, text + "#" * (REQUIREMENTS_CAP_BYTES - len(text) - 1) + "\n")
    _, result = sync(script_worker, project)
    assert result["status"] == "ok"


def test_a_sparse_in_file_is_refused_by_its_size(script_worker, project):
    with open(project / "environment" / "requirements.in", "wb") as f:
        f.truncate(1 << 40)
    assert refusal(script_worker, "/env/sync", {"project_root": str(project), "mode": "sync"}) == (
        400, {"error": "requirements_too_large"})


@pytest.mark.parametrize("kind", ["symlink", "folder", "fifo"])
def test_an_in_file_that_is_no_regular_file_is_refused(script_worker, project, tmp_path, kind):
    path = project / "environment" / "requirements.in"
    if kind == "symlink":
        (tmp_path / "real.in").write_text("tinyprint\n", encoding="utf-8")
        path.symlink_to(tmp_path / "real.in")
    elif kind == "folder":
        path.mkdir()
    else:
        os.mkfifo(path)
    assert refusal(script_worker, "/env/sync", {"project_root": str(project), "mode": "sync"}) == (
        400, {"error": "requirements_not_a_file"})


def test_a_txt_file_over_the_cap_is_refused(script_worker, project):
    write_in(project, "tinyprint\n")
    (project / "environment" / "requirements.txt").write_text("#" * (REQUIREMENTS_CAP_BYTES + 1), encoding="utf-8")
    assert refusal(script_worker, "/env/sync", {"project_root": str(project), "mode": "install"}) == (
        400, {"error": "requirements_too_large"})


async def test_uv_output_over_the_cap_is_not_kept():
    reader = asyncio.StreamReader()
    reader.feed_data(b"x" * 10)
    reader.feed_eof()
    assert await env._read_capped(reader, 10) == b"x" * 10
    reader = asyncio.StreamReader()
    reader.feed_data(b"x" * 11)
    reader.feed_eof()
    assert await env._read_capped(reader, 10) is None


def test_an_edit_in_one_venv_does_not_reach_another(script_worker, tmp_path):
    """UV_LINK_MODE=copy: with hardlinks, both venvs and the cache would
    share the file's inode."""
    a, b = tmp_path / "a", tmp_path / "b"
    for project in (a, b):
        (project / "environment").mkdir(parents=True)
        write_in(project, "tinyprint\n")
        assert sync(script_worker, project)[1]["status"] == "ok"
    original = site_file(script_worker, b).read_text(encoding="utf-8")
    with open(site_file(script_worker, a), "a", encoding="utf-8") as f:
        f.write("PLANTED = True\n")
    assert site_file(script_worker, b).read_text(encoding="utf-8") == original


def test_update_builds_a_new_venv(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    planted = site_file(script_worker, project, "planted.py")
    planted.write_text("x = 1\n", encoding="utf-8")
    _, result = sync(script_worker, project, mode="update")
    assert result["status"] == "ok"
    assert not planted.exists()
    assert state(script_worker, project) is not None


def test_a_sync_that_needs_no_new_venv_keeps_it(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    kept = site_file(script_worker, project, "kept.py")
    kept.write_text("x = 1\n", encoding="utf-8")
    sync(script_worker, project)
    assert kept.exists()


def test_delete_of_a_nested_path_does_not_touch_the_parent_projects_venv(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    # "lib" is also the name of a folder inside a venv.
    status, _ = post(script_worker, "/env/delete", json.dumps({"project_root": str(project / "lib")}).encode())
    assert status == 200
    assert state(script_worker, project) is not None
    assert site_file(script_worker, project).is_file()


def test_delete_with_leading_double_slashes_is_the_same_project(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    status, _ = post(script_worker, "/env/delete", json.dumps({"project_root": "/" + str(project)}).encode())
    assert status == 200 and state(script_worker, project) is None
    assert refusal(script_worker, "/env/delete", {"project_root": "//etc/x"}) == (
        400, {"error": "project_outside_projects"})


async def _call(app, path, payload):
    """One request to the worker app in this process: the status and the body."""
    sent = []
    body = json.dumps(payload).encode()
    messages = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        if messages:
            return messages.pop()
        await asyncio.Event().wait()

    async def send(message):
        sent.append(message)

    await app({"type": "http", "method": "POST", "path": path}, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    return status, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


async def test_delete_is_refused_while_a_sync_of_the_project_runs(tmp_path):
    """Deterministic: the key is marked busy by hand, as a running sync does."""
    root, envs = tmp_path / "root", tmp_path / "envs"
    (root / "demo").mkdir(parents=True)
    (envs / "venvs" / "demo").mkdir(parents=True)
    app = create_app(projects_root=root, envs_root=envs, python=Path(sys.executable))
    env._busy.add("demo")
    try:
        status, body = await _call(app, "/env/delete", {"project_root": str(root / "demo")})
    finally:
        env._busy.discard("demo")
    assert (status, json.loads(body)) == (409, {"error": "env_busy"})
    assert (envs / "venvs" / "demo").is_dir()
    status, _ = await _call(app, "/env/delete", {"project_root": str(root / "demo")})
    assert status == 200 and not (envs / "venvs" / "demo").exists()


async def test_a_sync_frees_its_key_when_it_ends(tmp_path, monkeypatch):
    root, envs = tmp_path / "root", tmp_path / "envs"
    # The same uv settings as the session worker: local wheels, no network.
    monkeypatch.setenv("WOCAI_ENVS_ROOT", str(envs))
    monkeypatch.setenv("WOCAI_UV_FIND_LINKS", os.environ["WOCAI_WHEELS"])
    monkeypatch.setenv("WOCAI_UV_OFFLINE", "1")
    (root / "demo" / "environment").mkdir(parents=True)
    (root / "demo" / "environment" / "requirements.in").write_text("tinyprint\n", encoding="utf-8")
    app = create_app(projects_root=root, envs_root=envs, python=Path(sys.executable))
    status, _ = await _call(app, "/env/sync", {"project_root": str(root / "demo"), "mode": "install"})
    assert status == 400 and "demo" not in env._busy
    status, _ = await _call(app, "/env/sync", {"project_root": str(root / "demo"), "mode": "sync"})
    assert status == 200 and "demo" not in env._busy


def test_a_package_that_does_not_exist_fails_and_the_log_names_it(script_worker, project):
    write_in(project, "no-such-package-xyz\n")
    lines, result = sync(script_worker, project)
    assert result["status"] == "failed"
    assert "no-such-package-xyz" in "\n".join(lines) + (result["error"] or "")
    assert state(script_worker, project) is None


def test_install_uses_the_pins_on_disk_and_refuses_stale_ones(script_worker, project):
    write_in(project, "tinyprint\n")
    _, compiled = sync(script_worker, project)
    (project / "environment" / "requirements.txt").write_text(compiled["pins"], encoding="utf-8")
    post(script_worker, "/env/delete", json.dumps({"project_root": str(project)}).encode())
    _, installed = sync(script_worker, project, mode="install")
    assert installed["status"] == "ok" and installed["txt_sha256"] == compiled["txt_sha256"]
    write_in(project, "needsdep\n")
    status, body = post(script_worker, "/env/sync", json.dumps(
        {"project_root": str(project), "mode": "install"}).encode())
    assert (status, json.loads(body)) == (400, {"error": "pins_stale"})


def test_install_without_pins_is_refused(script_worker, project):
    write_in(project, "tinyprint\n")
    status, body = post(script_worker, "/env/sync", json.dumps(
        {"project_root": str(project), "mode": "install"}).encode())
    assert (status, json.loads(body)) == (400, {"error": "pins_missing"})


def test_a_script_in_the_venv_cannot_import_the_backend(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    python = venv_of(script_worker, project) / "bin" / "python"
    out = subprocess.run([str(python), "-c", "import fastapi"], capture_output=True, text=True)
    assert out.returncode != 0 and "No module named 'fastapi'" in out.stderr


def test_delete_removes_the_venv(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    assert state(script_worker, project) is not None
    status, _ = post(script_worker, "/env/delete", json.dumps({"project_root": str(project)}).encode())
    assert status == 200 and state(script_worker, project) is None


def test_a_second_sync_of_the_same_project_is_refused_while_one_runs(script_worker, project):
    """Timing-dependent: the first sync can end before a second request
    arrives, and either request can take the lock first. So each status is
    kept with whether the other request ran all the time, and the test
    asserts only what that proves: when two requests overlapped, one of
    them was refused."""
    write_in(project, "tinyprint\n")
    body = json.dumps({"project_root": str(project), "mode": "sync"}).encode()
    thread_status = []
    first = threading.Thread(target=lambda: thread_status.append(post(script_worker, "/env/sync", body)[0]))
    first.start()
    seen = []
    for _ in range(200):
        alive = first.is_alive()
        status, _ = post(script_worker, "/env/sync", body)
        seen.append((status, alive and first.is_alive()))
        if status == 409 or not first.is_alive():
            break
    first.join()
    statuses = thread_status + [st for st, _ in seen]
    assert set(statuses) <= {200, 409}
    assert 409 in statuses or not any(alive for _, alive in seen)


def test_a_project_root_outside_the_projects_root_is_refused(script_worker):
    status, body = post(script_worker, "/env/state", json.dumps({"project_root": "/etc"}).encode())
    assert (status, json.loads(body)) == (400, {"error": "project_outside_projects"})


def test_the_envs_root_is_no_project(script_worker):
    envs = script_worker.parent / "envs"
    status, body = post(script_worker, "/env/state", json.dumps({"project_root": str(envs / "venvs")}).encode())
    assert (status, json.loads(body)) == (400, {"error": "project_outside_projects"})


def test_a_project_root_that_is_no_folder_is_refused(script_worker, tmp_path):
    status, body = post(script_worker, "/env/state", json.dumps({"project_root": str(tmp_path / "gone")}).encode())
    assert (status, json.loads(body)) == (400, {"error": "project_not_a_folder"})


def test_delete_of_a_project_that_is_gone_answers_ok(script_worker, tmp_path):
    status, body = post(script_worker, "/env/delete", json.dumps({"project_root": str(tmp_path / "gone")}).encode())
    assert (status, json.loads(body)) == (200, {"ok": True})


def test_a_bad_sync_body_is_refused(script_worker, project):
    status, body = post(script_worker, "/env/sync", json.dumps(
        {"project_root": str(project), "mode": "rebuild"}).encode())
    assert (status, json.loads(body)) == (400, {"error": "bad_request"})


async def test_a_sync_during_a_delete_is_refused(tmp_path, monkeypatch):
    """Deterministic: the delete's rmtree waits on an event, so the delete
    is still running when the sync and a second delete come in."""
    root, envs = tmp_path / "root", tmp_path / "envs"
    (root / "demo" / "environment").mkdir(parents=True)
    (root / "demo" / "environment" / "requirements.in").write_text("tinyprint\n", encoding="utf-8")
    (envs / "venvs" / "demo").mkdir(parents=True)
    app = create_app(projects_root=root, envs_root=envs, python=Path(sys.executable))
    entered, release = threading.Event(), threading.Event()
    real_rmtree = env.shutil.rmtree

    def held_rmtree(path, **kwargs):
        entered.set()
        release.wait(10)
        real_rmtree(path, **kwargs)

    monkeypatch.setattr(env.shutil, "rmtree", held_rmtree)
    deleting = asyncio.create_task(_call(app, "/env/delete", {"project_root": str(root / "demo")}))
    try:
        assert await asyncio.to_thread(entered.wait, 10)
        for mode in ("sync", "install", "update"):
            status, body = await _call(app, "/env/sync", {"project_root": str(root / "demo"), "mode": mode})
            assert (status, json.loads(body)) == (409, {"error": "env_busy"})
        status, body = await _call(app, "/env/delete", {"project_root": str(root / "demo")})
        assert (status, json.loads(body)) == (409, {"error": "env_busy"})
    finally:
        release.set()
        status, _ = await deleting
    assert status == 200 and "demo" not in env._busy
    assert not (envs / "venvs" / "demo").exists()
