"""table and fields blocks: strict shape and limits, like every other block."""

import pytest

from blocks import BlockError, validate_blocks


def table(**change):
    block = {"type": "table", "title": "T", "columns": ["A", "B"], "rows": [{"cells": ["x", 1]}]}
    return validate_blocks([block | change])[0]


def test_a_table_keeps_text_numbers_booleans_and_empty_values():
    block = table(rows=[{"cells": ["x", True]}, {"cells": [None, 2.5], "details": [{"title": "D", "columns": ["k"], "rows": [["v"]]}]}])
    assert block["rows"][1]["details"][0]["rows"] == [["v"]] and block["rows"][0]["cells"] == ["x", True]


@pytest.mark.parametrize("change", [
    {"columns": []}, {"columns": ["a"] * 9}, {"rows": []}, {"rows": [{"cells": ["only one"]}]},
    {"rows": [{"cells": ["x", {"nested": 1}]}]}, {"rows": [{"cells": ["x", float("nan")]}]}, {"rows": [{"cells": ["x", "y"], "html": "<b>"}]},
    {"rows": [{"cells": ["x" * 301, 1]}]}, {"rows": [{"cells": ["x", 1]}] * 51}, {"extra": 1},
    {"rows": [{"cells": ["x", 1], "details": [{"title": "D", "columns": ["k"], "rows": [["v"]] * 31}]}]},
])
def test_a_table_that_breaks_the_format_is_refused(change):
    with pytest.raises(BlockError):
        table(**change)


def test_fields_need_label_and_value_pairs():
    assert validate_blocks([{"type": "fields", "items": [{"label": "A", "value": 1}]}])[0]["items"] == [{"label": "A", "value": 1}]
    for bad in ([], [{"label": "A"}], [{"label": "A", "value": [1]}], [{"label": "", "value": 1}]):
        with pytest.raises(BlockError):
            validate_blocks([{"type": "fields", "items": bad}])
