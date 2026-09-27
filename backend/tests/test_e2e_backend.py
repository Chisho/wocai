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
    system = {"role": "system", "content": "... How this works: ..."}
    opening = {
        "role": "user",
        "content": "Run stage 10-a.\n\nYour run folder for this run is agents/a/runs/r1.\n\n...",
    }
    first = e2e_backend.agent_policy({"messages": [system, opening]})
    call = first[1]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "write_file" and "agents/a/runs/r1/report.md" in call["arguments"]
    second = e2e_backend.agent_policy({"messages": [system, opening, {"role": "tool", "content": "ok"}]})
    call = second[1]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "finish_stage" and "report.md" in call["arguments"]
    plain = e2e_backend.agent_policy(
        {"messages": [{"role": "system", "content": "no run here"}, {"role": "user", "content": "hi"}]}
    )
    assert plain[1]["choices"][0]["message"]["content"]
    # The run folder in the system message no longer counts: a stage names it
    # in the first user message.
    moved = {"role": "system", "content": "The run folder for this run is agents/a/runs/r1."}
    stale = e2e_backend.agent_policy({"messages": [moved, {"role": "user", "content": "go"}]})
    assert stale[1]["choices"][0]["message"]["content"]
