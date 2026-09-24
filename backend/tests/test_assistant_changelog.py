from wocai.assistant.changelog import summarize
from wocai.store.transcript import Change


def change(command: str, summary: str, *paths: str) -> Change:
    return Change(command=command, summary=summary, paths=list(paths))


def test_the_spec_example():
    changes = [
        change("CreateAgent", "added Agent 'extractor'", "agents/extractor"),
        change("CreateStage", "added stage 10-extract to 'extractor'", "agents/extractor/workflow/10-extract"),
        change("CreateStage", "added stage 20-classify to 'extractor'", "agents/extractor/workflow/20-classify"),
        change("CreateStage", "added stage 30-report to 'extractor'", "agents/extractor/workflow/30-report"),
        change("Connect", "wired input.pdf → extractor"),
    ]
    assert summarize(changes) == "added Agent 'extractor' + 3 stages, wired input.pdf → extractor"


def test_stages_added_to_an_existing_agent_stand_alone():
    changes = [
        change("CreateStage", "added stage 40-verify to 'extractor'", "agents/extractor/workflow/40-verify"),
    ]
    assert summarize(changes) == "added 1 stage to 'extractor'"


def test_writes_are_folded_by_name():
    changes = [change("WriteFile", f"wrote agents/x/workflow/{n}0-s/rules.md", f"agents/x/workflow/{n}0-s/rules.md") for n in range(1, 7)]
    assert summarize(changes) == "wrote rules.md ×6"
    mixed = [
        change("WriteFile", "wrote agents/x/soul.md", "agents/x/soul.md"),
        change("WriteFile", "wrote agents/x/workflow/10-a/rules.md", "agents/x/workflow/10-a/rules.md"),
    ]
    assert summarize(mixed) == "wrote soul.md, rules.md"


def test_runs_and_settings_keep_their_own_words():
    changes = [
        change("UpdateAgentSettings", "set 'extractor' model to zai", "agents/extractor/agent.json"),
        change("start_run", "started run 20260916-120000 of 'extractor'"),
    ]
    assert summarize(changes) == "set 'extractor' model to zai, started run 20260916-120000 of 'extractor'"


def test_no_changes():
    assert summarize([]) == "no changes"
