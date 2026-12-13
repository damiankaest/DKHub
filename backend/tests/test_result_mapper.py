"""The mapper turns real LiftTrace answers (PR 2 fixtures) and answers of an invented app into blocks."""

import json
from pathlib import Path

import pytest

from blocks import BlockError, validate_blocks
from data_profiles import LIFTTRACE
from result_mapper import map_result

FIXTURES = Path(__file__).parent / "fixtures" / "lifttrace"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["data"]


def test_filled_progress_becomes_a_chart_with_the_tool_values():
    payload = fixture("progress_filled")
    mapped = map_result(LIFTTRACE, "get_exercise_progress", {"exercise_name": payload["exercise_name"]}, payload)
    (chart,) = mapped.blocks
    assert chart["type"] == "line_chart"
    assert chart["series"][0]["points"] == [{"x": row["date"], "y": row["maxWeight"]} for row in payload["progress"]]
    assert chart["title"] == "Barbell Bench Press - Medium Grip: Höchstgewicht je Training"
    assert chart["y"]["unit"] is None  # LiftTrace does not say; the mapper does not guess
    assert not mapped.actions


def test_empty_range_is_a_sentence_not_a_chart():
    payload = fixture("progress_empty_range")
    (block,) = map_result(LIFTTRACE, "get_exercise_progress", {"exercise_name": payload["exercise_name"]}, payload).blocks
    assert block["type"] == "text"
    assert "2026-01-01" in block["text"] and "2026-01-31" in block["text"]


def test_ambiguous_answer_becomes_a_choice_that_replaces_only_the_name():
    payload = fixture("progress_ambiguous_partial")
    arguments = {"exercise_name": "bench press", "start": "2026-10-01", "end": "2026-11-30"}
    mapped = map_result(LIFTTRACE, "get_exercise_progress", arguments, payload)
    (choice,) = mapped.blocks
    assert choice["type"] == "choice"
    assert [o["label"] for o in choice["options"]] == payload["candidates"]
    assert "unvollständig" in choice["prompt"]  # ten candidates = the app's limit
    first = mapped.actions[choice["options"][0]["id"]]
    assert first == {"tool": "get_exercise_progress", "arguments": {**arguments, "exercise_name": payload["candidates"][0]}}
    assert all("tool" not in o and "arguments" not in o for o in choice["options"])  # the browser never sees calls


def test_the_name_that_cannot_be_selected_is_not_offered_again():
    payload = fixture("progress_ambiguous_exact_name")
    mapped = map_result(LIFTTRACE, "get_exercise_progress", {"exercise_name": "Decline Barbell Bench Press"}, payload)
    (choice,) = mapped.blocks
    assert [o["label"] for o in choice["options"]] == ["Wide-Grip Decline Barbell Bench Press"]
    assert "nicht gezielt auswählen" in choice["prompt"]


def test_only_the_name_itself_left_gives_text_without_choice():
    payload = {"ambiguous": True, "candidates": ["Row"]}
    (block,) = map_result(LIFTTRACE, "get_exercise_progress", {"exercise_name": "row"}, payload).blocks
    assert block["type"] == "text"


def test_tool_error_is_shown_as_text():
    (block,) = map_result(LIFTTRACE, "get_exercise_progress", {}, "No exercise matching 'x' found in the catalog.", is_error=True).blocks
    assert block["type"] == "text" and "No exercise matching" in block["text"]


def test_unexpected_shapes_do_not_crash():
    for payload in ({"progress": "no"}, {}, []):
        (block,) = map_result(LIFTTRACE, "get_exercise_progress", {}, payload).blocks
        assert block["type"] == "text"


def test_rows_without_usable_values_are_skipped_and_counted():
    payload = {"exercise_name": "X", "start": "a", "end": "b", "progress": [
        {"date": "2026-01-02", "maxWeight": 5}, {"date": "2026-01-01", "maxWeight": 4},
        {"date": "2026-01-03", "maxWeight": "n/a"}, {"maxWeight": 3}, "junk"]}
    (chart,) = map_result(LIFTTRACE, "get_exercise_progress", {}, payload).blocks
    assert [p["x"] for p in chart["series"][0]["points"]] == ["2026-01-01", "2026-01-02"]  # sorted
    assert "3" in chart["note"]


def test_an_unknown_tool_is_a_programming_error_not_an_answer():
    with pytest.raises(KeyError):
        map_result(LIFTTRACE, "delete_everything", {}, {})


# --- a second app that LiftTrace's code knows nothing about: a profile is all it takes
WEIGHT_APP = {"tools": {"list_entries": {
    "kind": "series", "rows": "data.entries", "x": "day", "x_kind": "date", "series_by": "person", "y": "kg",
    "y_label": "Körpergewicht", "unit": "kg", "title": "Körpergewicht",
    "ambiguous": {"flag": "many", "candidates": "names", "argument": "who", "prompt": "Wen?"}}}}


def test_another_app_maps_with_only_a_profile_including_one_line_per_group():
    payload = {"data": {"entries": [
        {"day": "2026-03-01", "person": "A", "kg": 80.5}, {"day": "2026-03-08", "person": "A", "kg": 80.1},
        {"day": "2026-03-01", "person": "B", "kg": 62}]}}
    (chart,) = map_result(WEIGHT_APP, "list_entries", {}, payload).blocks
    assert chart["y"] == {"label": "Körpergewicht", "unit": "kg"}
    assert {s["name"]: len(s["points"]) for s in chart["series"]} == {"A": 2, "B": 1}


def test_another_apps_ambiguity_uses_its_own_argument():
    mapped = map_result(WEIGHT_APP, "list_entries", {"who": "a"}, {"many": True, "names": ["Anna", "Alex"]})
    assert mapped.actions["o2"]["arguments"] == {"who": "Alex"}


# --- the block format itself
def test_validation_rejects_what_the_browser_must_never_render():
    bad = [
        [{"type": "html", "html": "<b>x</b>"}],
        [{"type": "text", "text": "x", "style": "red"}],
        [{"type": "line_chart", "title": "t", "x": {"label": "x", "kind": "date"}, "y": {"label": "y", "unit": None},
          "series": [{"name": "s", "points": [{"x": "not a date", "y": 1}]}]}],
        [{"type": "line_chart", "title": "t", "x": {"label": "x", "kind": "number"}, "y": {"label": "y", "unit": None},
          "series": [{"name": "s", "points": [{"x": 1, "y": float("nan")}]}]}],
        [{"type": "choice", "prompt": "p", "options": [{"id": "a b", "label": "x"}]}],
        [{"type": "choice", "prompt": "p", "options": [{"id": "a", "label": "x"}, {"id": "a", "label": "y"}]}],
        [],
        "text",
    ]
    for blocks in bad:
        with pytest.raises(BlockError):
            validate_blocks(blocks)


def test_browser_test_fixture_is_current():
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_block_fixture", Path(__file__).parents[2] / "scripts" / "make_block_fixture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    committed = json.loads(module.TARGET.read_text(encoding="utf-8"))
    assert committed == module.build(), "run: python scripts/make_block_fixture.py"
