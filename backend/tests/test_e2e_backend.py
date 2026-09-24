import pytest

from tests import e2e_backend


def test_the_e2e_backend_refuses_the_real_data_roots(tmp_path):
    with pytest.raises(SystemExit):
        e2e_backend.check_roots("/data/projects", str(tmp_path / "config"))
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(str(tmp_path / "projects"), "/data/config/sub")
    e2e_backend.check_roots(str(tmp_path / "projects"), str(tmp_path / "config"))


def test_the_e2e_backend_refuses_a_relative_root(tmp_path):
    # Git Bash on Windows rewrites `/tmp/e2e/...` on the command line into
    # `C:/Users/.../Temp/e2e/...`, which the container reads as a relative
    # path under its cwd — the repository's backend/ bind mount.
    with pytest.raises(SystemExit):
        e2e_backend.check_roots("C:/Users/someone/Temp/e2e/projects", str(tmp_path / "config"))
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(str(tmp_path / "projects"), "e2e/config")


def test_the_agent_policy_writes_then_finishes():
    system = {"role": "system", "content": "... The run folder for this run is agents/a/runs/r1. ..."}
    first = e2e_backend.agent_policy({"messages": [system, {"role": "user", "content": "go"}]})
    call = first[1]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "write_file" and "agents/a/runs/r1/report.md" in call["arguments"]
    second = e2e_backend.agent_policy({"messages": [system, {"role": "tool", "content": "ok"}]})
    call = second[1]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "finish_stage" and "report.md" in call["arguments"]
    plain = e2e_backend.agent_policy({"messages": [{"role": "system", "content": "no run here"}]})
    assert plain[1]["choices"][0]["message"]["content"]
