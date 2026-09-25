from typing import get_args

from wocai.runtime.context import Deliverable, Manifest, PreviousAttempt, build_stage_context
from wocai.store.runstate import EndedBy

SOUL = "# extractor\n\nYou pull requirements out of regulations."
RULES = "# Stage 10 — extract\n\n## Goal\n\nProduce 10-items.csv."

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


def test_the_soul_and_the_stage_rules_are_both_present_verbatim():
    """SPEC §5: the loop is given soul.md and the stage's rules.md. Verbatim,
    because a human edited that markdown expecting it to be what the agent reads."""
    system = context()[0].content
    assert SOUL in system
    assert RULES in system


def test_files_appear_as_paths():
    system = context()[0].content
    assert "files/spec.pdf" in system
    assert "agents/scanner/runs/20260902-090000/pages.csv" in system
    assert "agents/extractor/workflow/10-extract/scripts/parse.py" in system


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
    system = context(manifest=Manifest())[0].content
    assert "none" in system.lower()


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
    system = context(previous=previous)[0].content
    resume = system.split("How this works:")[1]
    assert "This is attempt 3 at this stage." in resume
    assert "Attempt 2 ended because the stage's token budget ran out (ended_by: budget)" in resume
    assert "Stopped after 40000 tokens." in resume
    assert "agents/extractor/runs/r1/run-report.md" in resume
    assert "Check what already exists before you do any work again." in resume


def test_an_interrupted_attempt_is_named_as_a_backend_stop():
    previous = PreviousAttempt(attempt=1, ended_by=None, reason=None)
    system = context(previous=previous)[0].content
    assert "Attempt 1 ended because the backend stopped during it (ended_by: none, interrupted)" in system
    assert "Its message: none was recorded" in system


def test_every_way_an_attempt_can_end_has_its_own_wording():
    for ended_by in get_args(EndedBy):
        system = context(previous=PreviousAttempt(attempt=1, ended_by=ended_by, reason="r"))[0].content
        assert f"(ended_by: {ended_by})" in system


def test_a_cut_run_folder_list_says_so():
    manifest = MANIFEST.model_copy(update={"run_files_cut": True})
    system = context(manifest=manifest)[0].content
    listing = system.split("Already in this run's folder:")[1].split("In your workspace")[0]
    assert "the list stops here" in listing and "list_files" in listing
    assert "the list stops here" not in context()[0].content


def test_the_agent_is_told_to_finish_as_soon_as_done_when_is_met():
    agreement = context()[0].content.split("How this works:")[1]
    assert "Call finish_stage as soon as everything under the rules' \"Done when\"" in agreement
    assert "A check that passed is not run again" in agreement


def test_a_first_attempt_carries_no_retry_wording():
    assert "attempt 2" not in context()[0].content.lower()


def test_every_reachable_path_is_also_shown_as_a_script_would_see_it():
    """BUG-009. The Phase 2 live exit test lost 1-3 iterations in every run
    to the same thing: the agent handed a script the project-relative path of
    a wired input, the script (cwd = run folder) could not find it, and the
    agent then guessed at '..' segments. Listing the script-side path beside
    the tool path removes the guess."""
    system = context()[0].content
    assert "files/spec.pdf   (from a script: ../../../../files/spec.pdf)" in system
    assert (
        "agents/scanner/runs/20260902-090000/pages.csv   "
        "(from a script: ../../../scanner/runs/20260902-090000/pages.csv)"
    ) in system
    assert "agents/extractor/runs/r1/00-notes.md   (from a script: 00-notes.md)" in system
    assert (
        "agents/extractor/workspace/helpers.py   (from a script: ../../workspace/helpers.py)"
    ) in system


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
    system = context(manifest=manifest)[0].content
    assert "agents/extractor/runs/r1/report.md — The requirements report." in system
    assert "agents/extractor/runs/r1/out/items.csv\n" in system
    assert "finish_stage" in system.split("What you deliver")[1]


def test_an_agent_with_no_template_is_told_it_declared_none():
    system = context()[0].content
    assert "What you deliver (your output template):\n  (none declared)" in system
