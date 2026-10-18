import pytest

from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.keyscan import KeyScanner
from wocai.store.paths import PathError

KEY = "sk-test-0123456789abcdef"
OTHER = "sk-other-fedcba9876543210"


@pytest.mark.parametrize("cut", range(1, len(KEY)))
def test_a_key_cut_over_two_blocks_is_found(cut):
    scan = KeyScanner([KEY]).new_file()
    data = b"xx" + KEY.encode() + b"yy"
    assert scan.feed(data[: 2 + cut]) is False
    assert scan.feed(data[2 + cut :]) is True


def test_a_key_in_one_block_is_found():
    assert KeyScanner([KEY]).new_file().feed(b"a" + KEY.encode() + b"b") is True


def test_a_key_cut_over_three_blocks_is_found():
    scan = KeyScanner([KEY]).new_file()
    raw = KEY.encode()
    assert scan.feed(b"x" + raw[:5]) is False
    assert scan.feed(raw[5:12]) is False
    assert scan.feed(raw[12:] + b"x") is True


def test_bytes_without_a_key_give_no_hit():
    scan = KeyScanner([KEY]).new_file()
    assert scan.feed(b"nothing to see here") is False
    assert scan.feed(b"sk-test-0123456789abcde") is False  # one byte short
    assert scan.feed(b"") is False


def test_a_hit_stays_a_hit():
    scan = KeyScanner([KEY]).new_file()
    assert scan.feed(KEY.encode()) is True
    assert scan.feed(b"more bytes") is True


def test_each_file_starts_with_no_tail():
    scanner = KeyScanner([KEY])
    raw = KEY.encode()
    first = scanner.new_file()
    assert first.feed(b"end" + raw[:10]) is False
    second = scanner.new_file()
    assert second.feed(raw[10:] + b"start") is False


def test_the_longest_key_sets_the_tail():
    scan = KeyScanner([OTHER, "sk-short-key-123456"]).new_file()
    raw = OTHER.encode()
    assert scan.feed(raw[:-1]) is False
    assert scan.feed(raw[-1:]) is True


def test_a_key_with_non_ascii_characters_is_found_as_bytes():
    key = "sk-clé-ü-0123456789"
    raw = key.encode("utf-8")
    scan = KeyScanner([key]).new_file()
    assert scan.feed(raw[:6]) is False  # cuts the two-byte character
    assert scan.feed(raw[6:]) is True


def test_no_keys_never_hit():
    scan = KeyScanner([]).new_file()
    assert scan.feed(b"anything at all") is False
    assert scan.feed(b"") is False


def test_an_empty_key_is_not_stored():
    scan = KeyScanner([""]).new_file()
    assert scan.feed(b"anything at all") is False
    assert repr(KeyScanner(["", KEY])) == "KeyScanner(1 keys)"


def test_the_scanner_never_shows_a_key():
    scanner = KeyScanner([KEY, OTHER])
    assert repr(scanner) == "KeyScanner(2 keys)"
    assert KEY not in repr(scanner)
    assert KEY not in str(scanner)
    assert KEY not in repr(scanner.new_file())


def _config(tmp_path):
    root = tmp_path / "config"
    root.mkdir()
    return ConfigStore(config_root=root), root


def test_the_config_scanner_holds_inline_and_file_keys(tmp_path):
    config, root = _config(tmp_path)
    (root / "other.key").write_text(OTHER + "\n", encoding="utf-8")
    config.save_model(
        ModelEntry(label="a", base_url="https://api.example.com/v1", model="m", api_key=KEY)
    )
    config.save_model(
        ModelEntry(
            label="b",
            base_url="https://api.example.com/v1",
            model="m",
            api_key_file="other.key",
        )
    )
    scanner = config.key_scanner()
    assert repr(scanner) == "KeyScanner(2 keys)"
    assert scanner.new_file().feed(b"x " + KEY.encode()) is True
    assert scanner.new_file().feed(b"x " + OTHER.encode()) is True
    assert scanner.new_file().feed(b"x nothing") is False


def test_the_config_scanner_with_no_models_never_hits(tmp_path):
    config, _ = _config(tmp_path)
    scanner = config.key_scanner()
    assert repr(scanner) == "KeyScanner(0 keys)"
    assert scanner.new_file().feed(b"anything") is False


def test_the_config_scanner_fails_closed_when_models_json_does_not_parse(tmp_path):
    config, root = _config(tmp_path)
    (root / "models.json").write_text("{ not json", encoding="utf-8")
    with pytest.raises(PathError):
        config.key_scanner()
