"""Offline D1 checks; never invoke the native gate."""

import json
from pathlib import Path
import tempfile

from diagnose import (
    ANCHORS,
    PHASES,
    Reporter,
    anchor_map,
    bounded_exception,
    bounded_worker,
)


def sanitized_fields():
    class RB:
        WORKER_STAGES = {"adapter"}
        COMPOSE_REASONS = {"closed"}

        @staticmethod
        def enum_value(value, choices):
            return value if type(value) is str and value in choices else "other"

        @staticmethod
        def safe_compose_diagnostic(value):
            return None

        @staticmethod
        def safe_callback(value):
            return {"name": "other", "label": "other"} if isinstance(value, dict) else None

    bad = "private payload /secret/example.bin"
    for arbitrary in (bad, [bad], {bad: bad}):
        assert bounded_exception(ValueError(arbitrary), {"good"}) == {
            "exception": "ValueError",
            "label": "other",
        }
        result = bounded_worker(
            {
                "stage": arbitrary,
                "reason": arbitrary,
                "check": arbitrary,
                "rbCallback": {"label": arbitrary, "name": arbitrary},
                "unrecognized": arbitrary,
            },
            RB,
            {"good"},
        )
        assert bad not in json.dumps(result)
        assert result == {
            "stage": "other",
            "reason": "other",
            "check": "other",
            "rbCallback": {"name": "other", "label": "other"},
        }
    assert bounded_exception(ValueError("good"), {"good"})["label"] == "good"


def main():
    sanitized_fields()
    anchors = "\n".join(ANCHORS)
    assert list(anchor_map(anchors).values()) == list(ANCHORS.values())
    try:
        anchor_map(anchors + "\n" + next(iter(ANCHORS)))
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate anchor accepted")
    for stop in PHASES:
        with tempfile.TemporaryDirectory() as p:
            path = Path(p) / "receipt.json"
            r = Reporter(path)
            for phase in PHASES[: PHASES.index(stop) + 1]:
                r.phase(phase)
            r.phase("source")
            report = json.loads(path.read_text())
            assert report["phase"] == stop
            assert report["markers"] == list(PHASES[: PHASES.index(stop) + 1])
            assert report["success"] is report["accepted"] is False
    print("D1 offline smoke OK")


if __name__ == "__main__":
    main()
