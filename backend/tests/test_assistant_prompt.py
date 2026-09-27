from wocai.assistant.prompt import PRIOR_TURNS_CAP, build_turn_context
from wocai.store.author import Author
from wocai.store.config import ModelView
from wocai.store.transcript import TurnRecord

SNAPSHOT = {
    "project": "demo",
    "nodes": [{"id": "n_1", "type": "input", "path": "files/source.pdf", "label": "source.pdf", "status": "ok", "parent": None}],
    "edges": [],
    "agents": {},
    "unplaced": [],
}
MODELS = [
    ModelView(label="zai", base_url="https://api.z.ai/api/coding/paas/v4", model="glm-5.3-flash", key_set=True, key_file="zai.key", temperature=0.2, max_tokens=4096),
]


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


def context(**overrides):
    fields = dict(
        project="demo",
        user_text="add an extractor agent wired to source.pdf and run it",
        snapshot=SNAPSHOT,
        models=MODELS,
        assistant_model="zai",
        prior=[],
        app_memory="",
        project_memory="",
    )
    fields.update(overrides)
    return build_turn_context(**fields)


def test_shape_is_system_then_history_then_the_user():
    messages = context()
    assert messages[0].role == "system"
    assert messages[-1].role == "user"
    assert messages[-1].content == "add an extractor agent wired to source.pdf and run it"


def test_the_object_model_and_the_house_style_are_taught():
    system = context()[0].content
    for phrase in ("Input", "Agent", "Workflow", "Stage", "Script", "Output", "output template", "data_in", "chain", "attach"):
        assert phrase in system
    for phrase in (
        "numbered with gaps",
        "one rules.md per stage",
        "Amendments",
        "Stop and name",
        "run report",
        "soul.md is identity",
        "trail stays on disk",
    ):
        assert phrase in system, phrase


def _flat(text: str) -> str:
    """Collapse the prompt's line-wrapping so a multi-word phrase can be
    checked regardless of exactly where a paragraph wraps in the source."""
    return " ".join(text.split())


def test_five_object_types_render_as_nodes_and_workflow_does_not():
    """SPEC §2: six kinds of object, five as canvas nodes; Workflow renders
    inside its agent's node rather than as a node of its own."""
    system = _flat(context()[0].content)
    assert "Five object types render as canvas nodes" in system
    assert "never a node of its own" in system


def test_the_three_edge_types_and_the_output_template_are_taught():
    system = _flat(context()[0].content)
    assert "data_in" in system and "chain" in system and "attach" in system
    assert "update_node's 'outputs'" in system
    assert "never added with add_node" in system
    assert "unplaced-files tray" in system
    assert "finish_stage declares that stage's own outputs" in system


def test_attachments_are_taught_and_the_model_is_text_only():
    system = _flat(context()[0].content)
    assert "Attachments" in system
    assert "Attached files:" in system
    assert "a name, not a picture" in system


def test_an_attachment_is_named_in_the_users_message():
    messages = context(attachments=["files/source.pdf"])
    user = messages[-1]
    assert user.role == "user"
    assert "Attached files:" in user.content and "files/source.pdf" in user.content
    assert user.content.startswith("add an extractor agent wired to source.pdf and run it")
    without = context()[-1]
    assert "Attached files:" not in without.content


def test_a_prior_turns_attachment_is_named_in_its_replayed_message():
    turn = prior(1)[0].model_copy(update={"attachments": ["files/source.pdf"]})
    messages = context(prior=[turn])
    replayed_user = next(m for m in messages if m.role == "user" and m.content != messages[-1].content)
    assert "Attached files:" in replayed_user.content and "files/source.pdf" in replayed_user.content


def test_the_snapshot_and_the_model_labels_are_in_the_system_message_without_secrets():
    system = context()[0].content
    assert '"files/source.pdf"' in system
    assert "zai" in system and "glm-5.3-flash" in system
    assert "api_key" not in system and "zai.key" not in system


def test_the_assistant_is_told_which_model_it_is_and_what_undo_means():
    system = context()[0].content
    assert "You are running on zai" in system
    assert "one undoable step for the user" in system


def test_prior_turns_are_text_only_and_capped():
    messages = context(prior=prior(PRIOR_TURNS_CAP + 5))
    users = [m for m in messages if m.role == "user"]
    assert len(users) == PRIOR_TURNS_CAP + 1
    assert "question 0" not in " ".join(m.content or "" for m in messages)
    assert "question 5" in users[0].content
    assistants = [m for m in messages if m.role == "assistant"]
    assert all(m.tool_calls == [] for m in assistants)
    assert assistants[0].content == "answer 5"


def test_a_failed_prior_turn_says_so_instead_of_inventing_a_reply():
    failed = prior(1)[0].model_copy(update={"status": "failed", "reply_text": None, "reason": "Stopped after 40 iterations"})
    messages = context(prior=[failed])
    assistant = next(m for m in messages if m.role == "assistant")
    assert "failed" in assistant.content and "40 iterations" in assistant.content


def test_the_todo_marker_never_appears():
    assert "{{TODO" not in context()[0].content


def test_both_memory_files_are_in_the_system_message_and_tail_capped():
    messages = context(app_memory="- 2026-09-18: prefers short replies", project_memory="- 2026-09-18: stage 20 must not invent categories")
    system = messages[0].content
    assert "What you remember (app-wide, from every project):" in system
    assert "prefers short replies" in system
    assert "What you remember about this project:" in system
    assert "must not invent categories" in system
    assert "remember" in system and "forget" in system  # the working agreement's paragraph
    empty = context(app_memory="", project_memory="")[0].content
    assert empty.count("(nothing yet)") == 2
    long = "\n".join(f"- 2026-09-18: fact {i}" for i in range(2000))
    capped = context(app_memory=long, project_memory="")[0].content
    assert "fact 1999" in capped and "fact 0\n" not in capped
    assert "was cut" in capped


def test_done_when_and_the_output_template_are_kept_in_sync_and_budgets_left_unset():
    """BUG-033: the Assistant set a 20 000-token budget too small for the
    stage, and a "Done when" that named a different file than the template."""
    system = _flat(context()[0].content)
    assert 'Keep each stage\'s "Done when" and the agent\'s output template in sync' in system
    assert "Leave an agent's budgets unset (no limit) unless the user asks for a limit." in system


def test_the_assistant_runs_scripts_and_syncs_the_environment_itself():
    """Phase 8C: the edit-sync-run loop, and the environment in the object model."""
    system = _flat(context()[0].content)
    assert "run_script" in system and "sync_environment" in system
    assert "You do not run scripts yourself" not in system
    assert "You can run an agent's script yourself (run_script) to test it before a full agent run" in system
    assert "edit environment/requirements.in, call sync_environment" in system
    assert "environment/requirements.txt (exact pins, written by sync_environment; never edit it)" in system
    assert "Finish with one full agent run." in system
    assert "then call run_script on the script that needs it" in system
    assert (
        "If sync_environment fails, read its log_tail or the log at log_path, correct "
        "environment/requirements.in, and sync again." in system
    )
