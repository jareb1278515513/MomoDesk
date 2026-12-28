import json
from pathlib import Path

import pytest

from momodesk.replay import events, scenario
from momodesk.state import Tasks


def test_documented_timeline():
    rows = Path(__file__).with_name("two_tasks.jsonl").read_bytes().splitlines()
    tasks = Tasks(known_idle=True)
    for (ms, event), line in zip(events(rows), rows, strict=True):
        assert tasks.update(ms, event).state == json.loads(line)["expect"]
    assert tasks.notices == 1


def test_generated_scenario_and_untrusted_expectation():
    rows = list(scenario())
    rows[0].update(expect="failed", prompt="private")
    assert list(events(rows)) == list(events(json.dumps(r).encode() for r in scenario()))
    assert "private" not in repr(list(events(rows)))


@pytest.mark.parametrize("bad", [
    b"private", b"\xff", b"null", b"{}", b'{"ms":2,"event":"private"}',
    {"ms": True, "event": "tick"}, {"ms": 2, "event": "wait", "turn": "A"},
    {"ms": 2, "event": "start", "turn": []}, {"ms": 1, "event": "tick"},
    {"ms": 2, "event": "tick", "seq": False}, {"ms": 2, "event": "tick", "child": 1},
])
def test_safe_error(bad):
    with pytest.raises(ValueError, match="第 2 行演示事件无效") as error:
        list(events([{"ms": 2, "event": "tick"}, bad]))
    assert error.value.__context__ is None
