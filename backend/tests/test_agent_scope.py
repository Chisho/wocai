import os
from pathlib import Path

import pytest

from wocai.runtime.scope import AgentScope
from wocai.store.layout import workflow_relpath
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
        # them out_of_scope would hide which gate did the work. That gate has
        # two codes, not one: a ".." segment never survives validate_segment, so
        # traversal comes back as invalid_name, while an absolute path is
        # refused by normalize_relpath as path_outside_project. Both are
        # resolve_in_project refusing; neither is ever out_of_scope.
        ("../escape.txt", "invalid_name"),
        (f"{WORKSPACE}/../../../escape.txt", "invalid_name"),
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
        # As in the read table: ".." dies in validate_segment, an absolute path
        # in normalize_relpath.
        ("../escape.txt", "invalid_name"),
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
        ("../escape.py", "invalid_name"),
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


@posix_only
def test_a_link_at_the_pins_grants_nothing(project):
    """The grant is the plain path: a link there grants neither its target
    nor itself, and a link out of the project does not stop the run."""
    (project / "environment").mkdir()
    (project / "environment" / "requirements.txt").symlink_to(project / "files" / "other.pdf")
    scope = AgentScope(project_root=project, agent=AGENT, run_id=RUN_ID)
    with pytest.raises(PathError):
        scope.resolve_read("environment/requirements.txt")
    with pytest.raises(PathError):
        scope.resolve_read("files/other.pdf")
    (project / "environment" / "requirements.txt").unlink()
    (project / "environment" / "requirements.txt").symlink_to("/etc/passwd")
    scope = AgentScope(project_root=project, agent=AGENT, run_id=RUN_ID)
    with pytest.raises(PathError):
        scope.resolve_read("environment/requirements.txt")


@posix_only
def test_a_linked_environment_folder_grants_nothing(project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "requirements.txt").write_text("x==1\n", encoding="utf-8")
    (project / "environment").symlink_to(outside)
    scope = AgentScope(project_root=project, agent=AGENT, run_id=RUN_ID)
    with pytest.raises(PathError):
        scope.resolve_read("environment/requirements.txt")


def test_the_plain_pins_file_is_readable(project):
    (project / "environment").mkdir()
    (project / "environment" / "requirements.txt").write_text("x==1\n", encoding="utf-8")
    scope = AgentScope(project_root=project, agent=AGENT, run_id=RUN_ID)
    assert scope.resolve_read("environment/requirements.txt") == (
        project / "environment" / "requirements.txt"
    ).resolve()


def test_readable_roots_lists_the_folders_then_the_exact_files(scope):
    assert scope.readable_roots() == (
        f"{WORKSPACE}/",
        f"{RUN}/",
        f"{WORKFLOW}/",
        "files/spec.pdf",
        "files/helper.py",
        UPSTREAM,
        "environment/requirements.txt",
    )


def test_an_agent_may_read_the_pins(scope, project):
    """What is installed is readable; what is wanted is the user's file."""
    assert scope.resolve_read("environment/requirements.txt") == (
        project / "environment" / "requirements.txt"
    ).resolve()
    with pytest.raises(PathError) as refused:
        scope.resolve_read("environment/requirements.in")
    assert refused.value.code == "out_of_scope"
    assert "environment/requirements.txt" in refused.value.message
    with pytest.raises(PathError):
        scope.resolve_write("environment/requirements.txt")


def test_the_scope_roots_match_the_store_layout(project, scope):
    """scope.py and layout.py each spell the agent folder convention as
    project-relative strings. Pinned so the two cannot drift apart."""
    assert scope.resolve_read(WORKSPACE) == (project / "agents" / AGENT / "workspace").resolve()
    assert scope.resolve_read(WORKFLOW) == (project / workflow_relpath(AGENT)).resolve()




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
