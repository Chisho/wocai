"""Tool results never carry a configured key (Phase 8B, security I-4)."""

from __future__ import annotations

from pathlib import Path

from wocai.store.config import ConfigStore, ModelEntry

KEY = "sk-redact-me-0123456789"
FILE_KEY = "sk-from-a-file-9876543210"


def store(tmp_path: Path) -> ConfigStore:
    config = ConfigStore(config_root=tmp_path)
    config.save_model(ModelEntry(label="a", base_url="http://x", model="m", api_key=KEY))
    (tmp_path / "b.key").write_text(FILE_KEY + "\n", encoding="utf-8")
    config.save_model(ModelEntry(label="b", base_url="http://x", model="m", api_key_file="b.key"))
    return config


def test_every_copy_of_every_key_is_redacted(tmp_path):
    text = f"out: {KEY}\nerr: {FILE_KEY} and again {KEY}"
    redact = store(tmp_path).redactor()
    assert redact(text) == "out: [redacted]\nerr: [redacted] and again [redacted]"


def test_text_without_a_key_is_unchanged(tmp_path):
    assert store(tmp_path).redactor()("nothing here") == "nothing here"


def test_the_resolution_happens_once_not_on_every_call(tmp_path, monkeypatch):
    """F4: `redactor()` reads models.json and every key file ONCE; the
    function it returns must not re-read either on every call it makes."""
    config = store(tmp_path)
    reads = []
    original = config._read_models
    monkeypatch.setattr(config, "_read_models", lambda: (reads.append(1), original())[1])
    redact = config.redactor()
    assert len(reads) == 1
    for _ in range(5):
        redact(f"a copy of {KEY}")
    assert len(reads) == 1


def test_a_key_cut_at_the_end_of_a_text_is_redacted(tmp_path):
    """The worker's output cap can cut a key in the middle; the app never
    sees the rest. A trailing prefix of 8 or more characters is redacted."""
    redact = store(tmp_path).redactor()
    assert redact(f"out: {KEY[:8]}") == "out: [redacted]"
    assert redact(f"out: {FILE_KEY[:15]}") == "out: [redacted]"
    # Shorter than 8: too common a string to call a key.
    assert redact(f"out: {KEY[:7]}") == f"out: {KEY[:7]}"
