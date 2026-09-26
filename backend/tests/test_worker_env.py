"""The worker's environment routes (Phase 8C), against the session worker and
the local wheels. No network: uv runs --offline --no-index --find-links."""

import hashlib
import json
import subprocess
import threading

import pytest

from tests.worker_harness import post, post_ndjson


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
    _, updated = sync(script_worker, project, mode="update")
    assert "tinyprint==2.0" in updated["pins"]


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
    python = next((script_worker.parent / "envs" / "venvs").rglob("demo/bin/python"))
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
