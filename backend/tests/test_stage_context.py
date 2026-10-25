import re
from typing import get_args

from wocai.runtime.context import (
    WORKING_AGREEMENT,
    Deliverable,
    Manifest,
    PreviousAttempt,
    build_stage_context,
)
from wocai.store.runstate import EndedBy

SOUL = "# extractor\n\nYou pull requirements out of regulations."
RULES = "# Stage 10 — extract\n\n## Goal\n\nProduce 10-items.csv."

RUN_ID = re.compile(r"\d{8}-\d{6}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
RESUME_TAIL = "If the rules' \"Done when\" is already met, confirm it once and call finish_stage."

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
        previous=None,
    )
    fields.update(overrides)
    return build_stage_context(**fields)


def test_the_context_is_a_system_message_and_an_opening_instruction():
    messages = context()
    assert [m.role for m in messages] == ["system", "user"]


def test_the_system_message_is_the_same_for_two_runs_and_a_resume():
    """Phase 8D R1: the provider's prompt cache hits only on an identical
    prefix. So the system message holds no run folder, run id or date."""
    first = context(run_folder="agents/a/runs/20260927-101500", previous=None)
    second = context(run_folder="agents/a/runs/20260927-111500", previous=None)
    resumed = context(
        run_folder="agents/a/runs/20260927-101500",
        previous=PreviousAttempt(attempt=1, ended_by="budget", reason="x"),
    )
    assert first[0].content == second[0].content == resumed[0].content
    assert not RUN_ID.search(first[0].content) and not DATE.search(first[0].content)


def test_the_first_user_message_holds_the_run_facts_in_order():
    msgs = context(
        run_folder="agents/a/runs/20260927-101500",
        previous=PreviousAttempt(attempt=1, ended_by="budget", reason="x"),
    )
    user = msgs[1].content
    assert user.startswith(
        "Run stage 10-extract.\n\nYour run folder for this run is agents/a/runs/20260927-101500."
    )
    order = [
        "Your run folder for this run is",
        "Files wired into this run:",
        "Outputs of upstream runs:",
        "Produced by earlier stages of this run:",
        "Already in this run's folder:",
        "In your workspace:",
        "Scripts attached to this stage:",
        "What you deliver (your output template):",
        "This is attempt 2 at this stage.",
    ]
    places = [user.index(part) for part in order]
    assert places == sorted(places)
    assert user.rstrip().endswith(RESUME_TAIL)
    assert "run folder is named in the first user message" in msgs[0].content


def test_the_system_message_carries_no_manifest_and_no_resume_facts():
    system = context(previous=PreviousAttempt(attempt=1, ended_by="budget", reason="x"))[0].content
    assert "agents/extractor/runs/r1" not in system
    assert "files/spec.pdf" not in system
    assert "This is attempt" not in system
    assert "What you deliver" not in system


def test_two_different_agents_share_the_working_agreement_as_the_same_prefix():
    """Phase 8D: the working agreement is the same for every agent and stage,
    so it comes first and all agents share it as one cache prefix."""
    one = context()[0].content
    other = context(
        agent="checker",
        soul="# checker\n\nYou check the extracted items.",
        rules="# Stage 20 — check\n\n## Goal\n\nProduce 20-checked.csv.",
        stage_folder="20-check",
        position=(2, 2),
        run_folder="agents/checker/runs/20260927-101500",
    )[0].content
    assert one != other
    prefix = WORKING_AGREEMENT + "\n\n"
    assert one.startswith(prefix) and other.startswith(prefix)
    assert one.encode()[: len(prefix.encode())] == other.encode()[: len(prefix.encode())]


def test_the_system_message_goes_from_the_most_shared_text_to_the_least():
    system = context()[0].content
    order = [
        "How this works:",
        "You are extractor, an agent in Wocai.",
        SOUL,
        "You are running stage 1 of 3 of your workflow: 10-extract.",
        RULES,
    ]
    places = [system.index(part) for part in order]
    assert places == sorted(places)
    assert system.endswith(RULES)


def test_the_soul_and_the_stage_rules_are_both_present_verbatim():
    """SPEC §5: the loop is given soul.md and the stage's rules.md. Verbatim,
    because a human edited that markdown expecting it to be what the agent reads."""
    system = context()[0].content
    assert SOUL in system
    assert RULES in system


def test_files_appear_as_paths():
    opening = context()[1].content
    assert "files/spec.pdf" in opening
    assert "agents/scanner/runs/20260902-090000/pages.csv" in opening
    assert "agents/extractor/workflow/10-extract/scripts/parse.py" in opening


def test_the_builder_cannot_inline_file_content_because_it_never_receives_any():
    """SPEC §5 is explicit: "paths, not inlined content". Asserting on the
    signature rather than on the output is what makes this hold for every
    input, not just this fixture — a builder that has no file-content
    parameter cannot inline one. `soul` and `rules` are the deliberate
    exceptions: they ARE the instructions, not data to be processed."""
    import inspect

    parameters = set(inspect.signature(build_stage_context).parameters)
    assert parameters == {
        "soul",
        "rules",
        "agent",
        "stage_folder",
        "position",
        "run_folder",
        "manifest",
        "previous",
    }


def test_the_context_says_where_the_agent_is_in_the_workflow():
    system = context(position=(2, 3))[0].content
    assert "stage 2 of 3" in system.lower()


def test_an_empty_manifest_section_says_so_rather_than_being_omitted():
    """An absent heading reads as "I was not told"; "none" reads as "there are
    none". The difference decides whether an agent goes looking."""
    opening = context(manifest=Manifest())[1].content
    assert "none" in opening.lower()


def test_the_context_explains_that_a_scripts_working_directory_is_the_run_folder():
    """The one real trap in the path convention: tools take project-relative
    paths, but a script sees the run folder as '.'. Saying so is cheaper than
    an agent losing three iterations to it."""
    system = context()[0].content
    assert "working directory" in system.lower()


def test_a_resumed_stage_is_told_its_attempt_how_the_last_one_ended_and_why():
    """BUG-033: each resumed attempt started from an empty context and did
    the finished work again. The resume facts are what it acts on first."""
    previous = PreviousAttempt(attempt=2, ended_by="budget", reason="Stopped after 40000 tokens.")
    resume = context(previous=previous)[1].content.split("Scripts attached to this stage:")[1]
    assert "This is attempt 3 at this stage." in resume
    assert "Attempt 2 ended because the stage's token budget ran out (ended_by: budget)" in resume
    assert "Stopped after 40000 tokens." in resume
    assert "agents/extractor/runs/r1/run-report.md" in resume
    assert "Check what already exists before you do any work again." in resume


def test_an_interrupted_attempt_is_named_as_a_backend_stop():
    previous = PreviousAttempt(attempt=1, ended_by=None, reason=None)
    opening = context(previous=previous)[1].content
    assert "Attempt 1 ended because the backend stopped during it (ended_by: none, interrupted)" in opening
    assert "Its message: none was recorded" in opening


def test_every_way_an_attempt_can_end_has_its_own_wording():
    for ended_by in get_args(EndedBy):
        opening = context(previous=PreviousAttempt(attempt=1, ended_by=ended_by, reason="r"))[1].content
        assert f"(ended_by: {ended_by})" in opening


def test_a_cut_run_folder_list_says_so():
    manifest = MANIFEST.model_copy(update={"run_files_cut": True})
    opening = context(manifest=manifest)[1].content
    listing = opening.split("Already in this run's folder:")[1].split("In your workspace")[0]
    assert "the list stops here" in listing and "list_files" in listing
    assert "the list stops here" not in context()[1].content


def test_the_agent_is_told_to_finish_as_soon_as_done_when_is_met():
    agreement = context()[0].content.split("How this works:")[1]
    assert "Call finish_stage as soon as everything under the rules' \"Done when\"" in agreement
    assert "A check that passed is not run again" in agreement


def test_a_first_attempt_carries_no_retry_wording():
    assert "attempt 2" not in context()[0].content.lower()
    assert "attempt 2" not in context()[1].content.lower()


def test_every_reachable_path_is_also_shown_as_a_script_would_see_it():
    """BUG-009. The Phase 2 live exit test lost 1-3 iterations in every run
    to the same thing: the agent handed a script the project-relative path of
    a wired input, the script (cwd = run folder) could not find it, and the
    agent then guessed at '..' segments. Listing the script-side path beside
    the tool path removes the guess. The listing is in the first user message;
    the teaching of the two forms stays in the system message."""
    teaching = context()[0].content
    assert "project-relative" in teaching
    assert "'<your run folder>/data.csv' is just 'data.csv'" in teaching
    assert "Every path listed in the first user message shows" in teaching
    assert "written in the first user message" in " ".join(teaching.split())
    assert "first message" not in teaching
    opening = context()[1].content
    assert "files/spec.pdf   (from a script: ../../../../files/spec.pdf)" in opening
    assert (
        "agents/scanner/runs/20260902-090000/pages.csv   "
        "(from a script: ../../../scanner/runs/20260902-090000/pages.csv)"
    ) in opening
    assert "agents/extractor/runs/r1/00-notes.md   (from a script: 00-notes.md)" in opening
    assert (
        "agents/extractor/workspace/helpers.py   (from a script: ../../workspace/helpers.py)"
    ) in opening


def test_the_context_says_that_script_args_are_passed_through_unchanged():
    system = context()[0].content
    assert "../../../../" in system
    assert "args" in system and "unchanged" in system


def test_the_deliverables_are_named_at_their_run_folder_path_with_their_description():
    """SPEC §5: the manifest carries the output template's names and
    descriptions, so the agent knows what it must produce — and where an
    Output will look for it."""
    manifest = MANIFEST.model_copy(
        update={
            "deliverables": (
                Deliverable(name="report.md", description="The requirements report."),
                Deliverable(name="out/items.csv"),
            )
        }
    )
    opening = context(manifest=manifest)[1].content
    assert "agents/extractor/runs/r1/report.md — The requirements report." in opening
    assert "agents/extractor/runs/r1/out/items.csv\n" in opening
    assert "finish_stage" in opening.split("What you deliver")[1]


def test_an_agent_with_no_template_is_told_it_declared_none():
    opening = context()[1].content
    assert "What you deliver (your output template):\n  (none declared)" in opening


def test_a_list_with_hidden_names_says_how_many():
    manifest = MANIFEST.model_copy(
        update={"run_files_hidden": 2, "workspace_hidden": 1, "stage_scripts": (), "stage_scripts_hidden": 1}
    )
    opening = context(manifest=manifest)[1].content
    run_part = opening.split("Already in this run's folder:")[1].split("In your workspace")[0]
    assert "(2 names hidden: the app cannot use them; rename them in VS Code)" in run_part
    workspace = opening.split("In your workspace:")[1].split("Scripts attached")[0]
    assert "(1 name hidden: the app cannot use it; rename it in VS Code)" in workspace
    scripts = opening.split("Scripts attached to this stage:")[1]
    assert "(none)" not in scripts.split("\n\n")[0]
    assert "hidden" not in context()[1].content


STAGE_RUN_LINE = (
    "This is a stage run: only this stage runs, and the later stages do not run in this run."
)


def test_the_stage_run_line_comes_after_the_run_folder_line_and_the_system_message_does_not_change():
    """Pass 8: the facts of a stage run go in the first user message only, so
    a stage run of stage 20 shares its cache prefix with stage 20 of a full
    run (8D R1)."""
    full = context(position=(2, 3))
    staged = context(
        position=(2, 3),
        manifest=MANIFEST.model_copy(update={"prior_source": "20261025-100000", "stage_run": True}),
    )
    assert staged[0].content == full[0].content
    parts = staged[1].content.split("\n\n")
    assert parts[:3] == [
        "Run stage 10-extract.",
        "Your run folder for this run is agents/extractor/runs/r1.",
        f"{STAGE_RUN_LINE} The results of the earlier stages were copied from run "
        "20261025-100000 into your run folder.",
    ]
    assert (
        "Produced by earlier stages (copied from run 20261025-100000):\n"
        "  agents/extractor/runs/r1/00-notes.md"
    ) in staged[1].content
    assert "Produced by earlier stages of this run:" not in staged[1].content
    assert "Produced by earlier stages of this run:\n" in full[1].content
    assert "stage run" not in full[1].content

    first = context(manifest=Manifest(stage_run=True))[1].content.split("\n\n")
    assert first[2] == (
        f"{STAGE_RUN_LINE} This is the first stage, so there are no earlier results."
    )
