"""Writes frontend/e2e/harness/blocks.json: the blocks the mapper produces from the recorded LiftTrace answers.

The browser test renders exactly these, so chart and choice are tested against real payloads.
Run from the repo root:  python scripts/make_block_fixture.py   (backend/tests/test_result_mapper.py checks it is current)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from data_profiles import LIFTTRACE  # noqa: E402
from result_mapper import map_result  # noqa: E402

FIXTURES = ROOT / "backend" / "tests" / "fixtures" / "lifttrace"
TARGET = ROOT / "frontend" / "e2e" / "harness" / "blocks.json"


def build() -> dict:
    def data(name):
        return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["data"]

    cases = {
        "filled": ("progress_filled", {"exercise_name": "Barbell Bench Press - Medium Grip"}),
        "empty": ("progress_empty_range", {"exercise_name": "Barbell Bench Press - Medium Grip"}),
        "ambiguous": ("progress_ambiguous_partial", {"exercise_name": "bench press"}),
    }
    return {key: map_result(LIFTTRACE, "get_exercise_progress", args, data(name)).blocks for key, (name, args) in cases.items()}


if __name__ == "__main__":
    TARGET.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("written", TARGET)
