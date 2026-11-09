"""The prompt file of an Assistant turn (copilot-local design §8.3): the
instructions, the project now, the last turns, the message and the paths of
the attached files."""

import json
import re

from wocai.assistant.prompt import INSTRUCTIONS, OPEN_INSTRUCTIONS, PRIOR_TURNS, turn_prompt
from wocai.store.author import Author
from wocai.store.transcript import TurnRecord

SNAPSHOT = {
    "project": "demo",
    "nodes": [{"id": "n_1", "type": "input", "path": "files/raport ştiinţific.pdf", "label": "raport ştiinţific.pdf", "status": "ok", "parent": None}],
    "edges": [],
    "agents": {},
    "not_on_canvas": [],
    "not_declared": [],
}
MESSAGE = "add an extractor agent wired to source.pdf and run it"


def prior(n: int) -> list[TurnRecord]:
    return [
        TurnRecord(
            turn_id=f"20260916-1000{i:02d}",
            project="demo",
            status="finished",
            created_at=f"2026-09-16T10:00:{i:02d}Z",
            requested_by=Author(),
            user_text=f"question {i}",
            reply_text=f"answer {i}",
        )
        for i in range(n)
    ]


def prompt(**overrides) -> str:
    fields = dict(
        instructions=INSTRUCTIONS, snapshot=SNAPSHOT, prior=[], user_text=MESSAGE, attachments=[], time_limit_s=900
    )
    fields.update(overrides)
    return turn_prompt(**fields)


def _flat(text: str) -> str:
    """Collapse the prompt's line-wrapping so a multi-word phrase can be
    checked regardless of exactly where a paragraph wraps in the source."""
    return " ".join(text.split())


def section(text: str, title: str) -> str:
    """The body of one `## <title>` section."""
    start = text.index(f"## {title}\n") + len(f"## {title}\n")
    end = text.find("\n## ", start)
    return text[start:] if end == -1 else text[start:end]


def test_the_sections_come_in_order():
    text = prompt()
    titles = re.findall(r"^## (.+)$", text, flags=re.MULTILINE)
    assert titles[:2] == ["Your instructions", "Your time limit"]
    assert titles[-4:] == [
        "The project now", "The conversation before this message", "The user's message", "Attached files",
    ]
    assert section(text, "The user's message").strip() == MESSAGE
    assert text.endswith("## Attached files\n\n(none)\n")


def test_the_project_is_the_snapshot_as_json_with_its_non_ascii_names():
    body = section(prompt(), "The project now")
    block = body[body.index("```json\n") + len("```json\n") : body.rindex("\n```")]
    assert json.loads(block) == SNAPSHOT
    assert "raport ştiinţific.pdf" in block


def test_the_object_model_and_the_house_style_are_taught():
    text = prompt()
    for phrase in ("Input", "Agent", "Workflow", "Stage", "Script", "Output", "output template", "data_in", "chain", "attach"):
        assert phrase in text
    for phrase in (
        "numbered with gaps",
        "one rules.md per stage",
        "Amendments",
        "Stop and name",
        "run report",
        "soul.md is identity",
        "trail stays on disk",
    ):
        assert phrase in text, phrase


def test_five_object_types_render_as_nodes_and_workflow_does_not():
    """SPEC §2: six kinds of object, five as canvas nodes; Workflow renders
    inside its agent's node rather than as a node of its own."""
    text = _flat(prompt())
    assert "Five object types render as canvas nodes" in text
    assert "never a node of its own" in text


def test_the_three_edge_types_and_the_output_template_are_taught():
    text = _flat(prompt())
    assert "data_in" in text and "chain" in text and "attach" in text
    assert "update_node's 'outputs'" in text
    assert "never added with add_node" in text
    assert "Not declared" in text
    assert "finish-stage declares that stage's own outputs" in text


def test_copilot_is_told_how_to_change_files_and_the_structure():
    """copilot-local §8.3: its own file tool, in UTF-8, for text files; the
    wocai command for the structure and the runs; JSON through @file."""
    text = _flat(INSTRUCTIONS)
    assert "Read and change text files with your own file tools" in text
    assert "Write each file in UTF-8." in text
    assert "Do not write a file with PowerShell `>` or `Out-File`" in text
    assert "Change the structure of the project and start runs only with the wocai command" in text
    for command in (
        "get-canvas", "add-node", "update-node", "remove-node", "delete-stage", "connect", "disconnect",
        "move-node", "start-run", "resume-run", "wait-for-run", "get-run-status",
    ):
        assert command in text, command
    assert "run-script" not in text and "run-script" in _flat(OPEN_INSTRUCTIONS)
    assert '`--outputs "@<file>"`' in text
    assert "Windows PowerShell 5.1 removes the double quotes inside an argument" in text
    assert "Stages are numbered with gaps: 10-, 20-, 30-." in text


def test_copilot_is_told_what_it_must_never_edit():
    text = _flat(INSTRUCTIONS)
    assert (
        "Never edit canvas.json, agents/<agent>/agent.json, the history/ folder, the assistant/ "
        "folder or anything under agents/<agent>/runs/ with your file tools."
    ) in text
    assert "Never edit the workspace of an agent while that agent runs" in text


def test_attachments_are_paths_in_their_own_section():
    text = prompt(attachments=["files/source.pdf", "files/raport ştiinţific.pdf"])
    assert section(text, "Attached files").strip() == "- files/source.pdf\n- files/raport ştiinţific.pdf"
    assert "Attachments." in _flat(INSTRUCTIONS)


def test_the_first_turn_says_so():
    assert section(prompt(), "The conversation before this message").strip() == (
        "(This is the first turn of this project.)"
    )


def test_the_last_ten_turns_are_given_oldest_first():
    assert PRIOR_TURNS == 10
    body = section(prompt(prior=prior(13)), "The conversation before this message")
    assert "question 2" not in body
    assert body.index("question 3") < body.index("question 12")
    assert body.count("**User:**") == 10
    assert "**User:** question 12\n\n**Assistant:** answer 12" in body


def test_a_prior_turns_attachment_is_named():
    turn = prior(1)[0].model_copy(update={"attachments": ["files/source.pdf"]})
    body = section(prompt(prior=[turn]), "The conversation before this message")
    assert "**User:** question 0\n\nAttached files: files/source.pdf\n\n**Assistant:** answer 0" in body


def test_a_failed_prior_turn_says_so_instead_of_inventing_a_reply():
    failed = prior(1)[0].model_copy(
        update={"status": "failed", "reply_text": None, "reason": "The turn passed its time limit of 15 min."}
    )
    body = section(prompt(prior=[failed]), "The conversation before this message")
    assert "**Assistant:** (that turn failed: The turn passed its time limit of 15 min.)" in body


def test_what_undo_means():
    assert "one undoable step for the user" in _flat(INSTRUCTIONS)


def test_a_removed_stage_is_checked_on_the_canvas_and_in_the_stage_list():
    """BUG-050: the runner finds stages from the workflow folders, so a stage
    with no node still runs. The Assistant deletes what the user wants gone,
    checks both places, and says when a removal is on the canvas only."""
    text = _flat(INSTRUCTIONS)
    assert "A run executes the stage folders, not the canvas" in text
    assert "When the user wants a stage gone, use delete_stage." in text
    assert "remove_node without 'delete_backing' keeps the folder, and the stage still runs." in text
    assert "'stages_not_on_canvas'" in text
    assert "with no stage number stops every run of the agent, and 'stages_error' names it" in text
    assert "Before you report success, run get-canvas and check both the nodes and the agent's 'stages'" in text
    assert "If the agent's 'stages_error' is not null, tell the user what it says." in text
    assert "say clearly that the removal is on the canvas only" in text
    assert "Run folders and the history stay" in text
    assert "To move a stage to another agent, make the new stage there first" in text


def test_the_todo_marker_never_appears():
    assert "{{TODO" not in prompt()


def test_done_when_and_the_output_template_are_kept_in_sync_and_the_time_limit_left_unset():
    """BUG-033: the Assistant set a rail too small for the stage, and a
    "Done when" that named a different file than the template."""
    text = _flat(INSTRUCTIONS)
    assert 'Keep each stage\'s "Done when" and the agent\'s output template in sync' in text
    assert "Leave an agent's time limit unset (the app default) unless the user asks for a limit." in text


def test_the_assistant_runs_scripts_itself_with_the_one_venv():
    """The run-fix loop, and the one venv in the object model (copilot-local
    design §8.2): no environment to sync. Sandbox mode (SPEC §6): the script
    runs in the shell of the turn, and run_script is not named."""
    text = _flat(INSTRUCTIONS)
    assert "run_script" not in text and "sync_environment" not in text
    assert "environment/" not in text
    assert "You can run an agent's script yourself to test it before a full agent run" in text
    assert "Scripts run with the Python of Wocai's one venv." in text
    assert "To test a script: run it in your shell with `python`, read its output, fix, repeat." in text
    assert "Finish with one full agent run." in text
    assert "Put temporary files in $env:TEMP." in text
    assert "no internet, no local network, no git and no node" in text
    assert "InitializeDefaultDrives" in text


def test_in_mode_off_the_assistant_tests_a_script_with_run_script():
    text = _flat(OPEN_INSTRUCTIONS)
    assert "To test a script: call run_script on it, read its output, fix, repeat." in text
    assert "InitializeDefaultDrives" not in text


def test_the_assistant_is_told_not_to_change_the_packages_of_the_venv():
    """Nothing in the venv stops pip, so the prompt does not say that the
    Assistant cannot add packages: it says not to (ruling R34, F2)."""
    text = _flat(INSTRUCTIONS)
    assert "cannot add packages" not in text
    assert "Do not run pip, and do not install, upgrade or remove a Python package." in text
    assert "tell the user which package it is" in text


def test_the_turn_is_told_its_time_limit_and_to_end_each_wait_before_it():
    """Ruling R34, F14: a wait_for_run past the turn's limit ends the turn
    with no answer; the turn says that the run goes on."""
    body = _flat(section(prompt(time_limit_s=900), "Your time limit"))
    assert "a time limit of 15 min from its start" in body
    assert "give wait-for-run a --timeout-s that ends well before it" in body
    assert "say that the run goes on" in body
    assert "a time limit of 90 s" in _flat(prompt(time_limit_s=90))


def test_no_memory_and_no_model_list():
    """copilot-local §9.3: the memory files are gone, and Copilot's model is
    a setting, not a list the Assistant chooses from."""
    text = _flat(INSTRUCTIONS)
    assert "remember" not in text and "forget" not in text and "memory" not in text.lower()
    assert "read_file" not in text and "write_file" not in text and "list_files" not in text


def test_the_prompt_has_the_stage_run_sentences_and_no_pin():
    """Pass 8: when to run one stage alone, and that later Outputs go stale.
    The Output pin is gone from the prompt (design §10)."""
    text = _flat(INSTRUCTIONS)
    assert (
        "Use start_run with 'stage' to run one stage alone: after you changed the rules of "
        "that stage, or after a run failed at that stage. It uses the results of the earlier "
        "stages from the newest run that has them; the Outputs that later stages made show as "
        "stale until a run makes them again."
    ) in text
    assert "pinned_run" not in text
    assert not re.search(r"\bpin(ned)?\b", text)
