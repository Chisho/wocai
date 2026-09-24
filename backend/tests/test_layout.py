import pytest

from wocai.store.layout import (
    insert_stage_number,
    next_stage_number,
    parse_stage_folder,
    renumber,
    stage_folder,
)
from wocai.store.paths import PathError


@pytest.mark.parametrize(
    "name,expected",
    [("10-extract", (10, "extract")), ("05-a", (5, "a")), ("120-long-name", (120, "long-name"))],
)
def test_parses_a_numbered_stage_folder(name, expected):
    assert parse_stage_folder(name) == expected


@pytest.mark.parametrize("name", ["extract", "-extract", "10extract", ""])
def test_rejects_a_folder_that_is_not_a_numbered_stage(name):
    with pytest.raises(PathError) as exc:
        parse_stage_folder(name)
    assert exc.value.code == "invalid_name"


def test_formats_a_stage_folder_with_two_digit_padding():
    assert stage_folder(10, "extract") == "10-extract"
    assert stage_folder(5, "a") == "05-a"
    assert stage_folder(120, "b") == "120-b"


def test_first_stage_is_numbered_ten():
    assert next_stage_number([]) == 10


def test_each_appended_stage_leaves_a_gap_of_ten():
    assert next_stage_number([10]) == 20
    assert next_stage_number([10, 20, 30]) == 40


def test_inserting_between_two_stages_takes_the_midpoint():
    assert insert_stage_number([10, 20], after=10) == 15


def test_inserting_after_the_last_stage_appends():
    assert insert_stage_number([10, 20], after=20) == 30


def test_inserting_at_the_front_halves_the_first_number():
    assert insert_stage_number([10, 20], after=None) == 5


def test_inserting_at_the_front_of_an_empty_workflow_starts_at_ten():
    assert insert_stage_number([], after=None) == 10


def test_signals_a_renumber_when_no_gap_remains_between_neighbours():
    assert insert_stage_number([10, 11], after=10) is None


def test_signals_a_renumber_when_no_gap_remains_at_the_front():
    assert insert_stage_number([1, 20], after=None) is None


def test_rejects_inserting_after_a_stage_that_does_not_exist():
    with pytest.raises(PathError) as exc:
        insert_stage_number([10, 20], after=15)
    assert exc.value.code == "not_found"


def test_renumber_restores_gaps_of_ten_in_the_given_order():
    assert renumber(["extract", "classify", "report"]) == [
        "10-extract",
        "20-classify",
        "30-report",
    ]
