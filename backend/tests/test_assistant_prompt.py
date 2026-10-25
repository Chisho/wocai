import re

import pytest

from wocai.assistant.prompt import PRIOR_TURNS_MAX, build_turn_context, kept_prior_turns
from wocai.store.author import Author
from wocai.store.config import ModelView
from wocai.store.transcript import TurnRecord

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

SNAPSHOT = {
    "project": "demo",
    "nodes": [{"id": "n_1", "type": "input", "path": "files/source.pdf", "label": "source.pdf", "status": "ok", "parent": None}],
    "edges": [],
    "agents": {},
    "not_on_canvas": [],
    "not_declared": [],
}
MODELS = [
    ModelView(label="zai", base_url="https://api.z.ai/api/coding/paas/v4", model="glm-5.3-flash", key_set=True, key_file="zai.key", temperature=0.2, max_tokens=4096, context_window=None, prices=None, send_reasoning=False, reasoning_effort=None),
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


def count_prior_turns_in(messages: list) -> int:
    """The number of earlier-turn user messages a built context carries —
    every user message between the system message and the current one."""
    return sum(1 for m in messages[1:-1] if m.role == "user")


def test_shape_is_system_then_history_then_the_user():
    messages = context()
    assert messages[0].role == "system"
    assert messages[-1].role == "user"
    assert messages[-1].content.endswith("add an extractor agent wired to source.pdf and run it")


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
    assert "Not declared" in system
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
    assert user.content.startswith("Canvas now:")
    assert "add an extractor agent wired to source.pdf and run it" in user.content
    assert "Attached files:" in user.content and user.content.endswith("- files/source.pdf")
    without = context()[-1]
    assert "Attached files:" not in without.content


def test_a_prior_turns_attachment_is_named_in_its_replayed_message():
    turn = prior(1)[0].model_copy(update={"attachments": ["files/source.pdf"]})
    messages = context(prior=[turn])
    replayed_user = next(m for m in messages if m.role == "user" and m.content != messages[-1].content)
    assert "Attached files:" in replayed_user.content and "files/source.pdf" in replayed_user.content
    # A replayed earlier turn carries no snapshot — only the current turn's
    # user message opens with one (Phase 8D R2).
    assert not replayed_user.content.startswith("Canvas now:")


def test_the_system_message_has_no_snapshot_no_id_and_no_time():
    """Phase 8D R2: the provider's prompt cache hits only on an identical
    prefix, so nothing that changes every turn — a run id, a date, the
    canvas itself — sits in the system message."""
    messages = context(snapshot={"latest_run": {"run_id": "20260927-101500", "status": "finished"}})
    assert "20260927-101500" not in messages[0].content
    assert not DATE.search(messages[0].content)
    assert messages[-1].content.startswith("Canvas now:") and "20260927-101500" in messages[-1].content


def test_two_turns_with_a_changed_canvas_share_every_message_but_the_last():
    a = context(snapshot={"nodes": 1}, prior=prior(12))
    b = context(snapshot={"nodes": 2}, prior=prior(12))
    assert [m.model_dump() for m in a[:-1]] == [m.model_dump() for m in b[:-1]]


@pytest.mark.parametrize(
    "count, kept",
    [(0, 0), (20, 20), (30, 30), (31, 21), (39, 29), (40, 20), (41, 21)],
)
def test_the_window_slides_in_batches(count, kept):
    assert kept_prior_turns(count) == kept
    assert count_prior_turns_in(context(prior=prior(count))) == kept


@pytest.mark.parametrize("first, last, start", [(31, 39, 10), (40, 49, 20), (50, 59, 30)])
def test_the_start_of_the_kept_turns_stays_fixed_between_drops(first, last, start):
    """The kept turns start at the same earlier turn for every count between
    two drops, so the kept prefix does not change."""
    for count in range(first, last + 1):
        assert count - kept_prior_turns(count) == start


def test_the_assistant_is_told_which_model_it_is_and_what_undo_means():
    system = context()[0].content
    assert "You are running on zai" in system
    assert "one undoable step for the user" in system


def test_prior_turns_are_text_only_and_windowed():
    """kept_prior_turns(35) == 25 — a window mid-batch (Phase 8D R2): the
    oldest 10 of 35 earlier turns are dropped, not just the oldest 5."""
    messages = context(prior=prior(PRIOR_TURNS_MAX + 5))
    users = [m for m in messages if m.role == "user"]
    assert len(users) == 25 + 1
    assert "question 9" not in " ".join(m.content or "" for m in messages)
    assert "question 10" in users[0].content
    assistants = [m for m in messages if m.role == "assistant"]
    assert all(m.tool_calls == [] for m in assistants)
    assert assistants[0].content == "answer 10"


def test_a_failed_prior_turn_says_so_instead_of_inventing_a_reply():
    failed = prior(1)[0].model_copy(update={"status": "failed", "reply_text": None, "reason": "Stopped after 40 iterations"})
    messages = context(prior=[failed])
    assistant = next(m for m in messages if m.role == "assistant")
    assert "failed" in assistant.content and "40 iterations" in assistant.content


def test_the_todo_marker_never_appears():
    assert "{{TODO" not in context()[0].content


def test_the_system_message_gives_the_models_then_the_app_memory_then_the_project_memory():
    """R2 and SPEC §6: the fixed text, then the models list, then the app
    memory, then the project memory."""
    system = context(app_memory="- app fact", project_memory="- project fact")[0].content
    models = system.index("You are running on zai")
    app = system.index("What you remember (app-wide, from every project):")
    project = system.index("What you remember about this project:")
    agreement = system.index("Memory. You have two memory files")
    assert agreement < models < app < project
    assert system.rstrip().endswith("- project fact")


def test_memories_and_models_are_still_in_the_system_message():
    messages = context(app_memory="- 2026-09-18: prefers short replies", project_memory="- 2026-09-18: stage 20 must not invent categories")
    system = messages[0].content
    assert "What you remember (app-wide, from every project):" in system
    assert "prefers short replies" in system
    assert "What you remember about this project:" in system
    assert "must not invent categories" in system
    assert "remember" in system and "forget" in system  # the working agreement's paragraph
    assert "zai" in system and "glm-5.3-flash" in system
    assert "api_key" not in system and "zai.key" not in system
    empty = context(app_memory="", project_memory="")[0].content
    assert empty.count("(nothing yet)") == 2
    long = "\n".join(f"- 2026-09-18: fact {i}" for i in range(2000))
    capped = context(app_memory=long, project_memory="")[0].content
    assert "fact 1999" in capped and "fact 0\n" not in capped
    assert "was cut" in capped


def test_the_snapshot_is_in_the_user_message_not_the_system_message():
    messages = context()
    assert '"files/source.pdf"' in messages[-1].content
    assert '"files/source.pdf"' not in messages[0].content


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


def test_the_prompt_has_the_stage_run_sentences_and_no_pin():
    """Pass 8: when to run one stage alone, and that later Outputs go stale.
    The Output pin is gone from the prompt (design §10)."""
    system = _flat(context()[0].content)
    assert (
        "Use start_run with 'stage' to run one stage alone: after you changed the rules of "
        "that stage, or after a run failed at that stage. It uses the results of the earlier "
        "stages from the newest run that has them; the Outputs that later stages made show as "
        "stale until a run makes them again."
    ) in system
    assert "pinned_run" not in system
    assert not re.search(r"\bpin(ned)?\b", system.replace("exact pins", ""))
