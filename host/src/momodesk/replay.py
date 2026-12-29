"""合成场景和 JSONL 回放。只接收演示事件，不解释真实客户端原始消息。"""

import json
from collections.abc import Iterable, Iterator

from .state import TURN_EVENTS, Event

CONTROL = {"tick", "lost", "idle", "switch", "disconnect", "reconnect"}


def scenario() -> Iterator[dict]:
    """先完整回放双任务样例，再切换形象、停止和断线。"""
    yield {"ms": 0, "event": "start", "turn": "A"}
    yield {"ms": 200, "event": "start", "turn": "B"}
    yield {"ms": 300, "event": "wait", "turn": "B", "request": "r1"}
    yield {"ms": 400, "event": "failed", "turn": "A"}
    yield {"ms": 500, "event": "resolve", "turn": "B", "request": "r1"}
    yield {"ms": 600, "event": "seen", "turn": "A"}
    yield {"ms": 1500, "event": "completed", "turn": "B"}
    yield {"ms": 1600, "event": "switch"}
    yield {"ms": 2200, "event": "completed", "turn": "B"}
    yield {"ms": 121499, "event": "tick"}
    yield {"ms": 121500, "event": "tick"}
    yield {"ms": 122000, "event": "start", "turn": "C"}
    yield {"ms": 123000, "event": "switch"}
    yield {"ms": 123200, "event": "Stop", "turn": "C"}
    yield {"ms": 123400, "event": "start", "turn": "C"}
    yield {"ms": 124000, "event": "stopped", "turn": "C"}
    yield {"ms": 127000, "event": "lost"}
    yield {"ms": 127001, "event": "disconnect"}
    yield {"ms": 136999, "event": "tick"}
    yield {"ms": 137000, "event": "tick"}
    yield {"ms": 137050, "event": "idle"}
    yield {"ms": 137100, "event": "reconnect"}


def _parse(row: dict, previous: int) -> tuple[int, Event]:
    if not isinstance(row, dict):
        raise ValueError
    ms, kind = row["ms"], row["event"]
    if type(ms) is not int or not previous <= ms <= 2**31 - 1:
        raise ValueError
    if kind not in TURN_EVENTS and kind not in CONTROL:
        raise ValueError
    seq = row.get("seq")
    if seq is not None and (type(seq) is not int or seq < 0):
        raise ValueError
    if type(row.get("child", False)) is not bool:
        raise ValueError
    for key in ("session", "turn", "request", "event_id"):
        if key in row and (not isinstance(row[key], str) or not 1 <= len(row[key]) <= 256):
            raise ValueError
    if kind in TURN_EVENTS and "turn" not in row:
        raise ValueError
    if kind in ("wait", "resolve") and "request" not in row:
        raise ValueError
    return ms, Event(kind, row.get("turn", ""), row.get("request", ""),
                     row.get("session", "default"), event_id=row.get("event_id", ""),
                     seq=seq, child=row.get("child", False))


def events(rows: Iterable[bytes | dict]) -> Iterator[tuple[int, Event]]:
    previous = 0
    for number, row in enumerate(rows, 1):
        try:
            if isinstance(row, bytes):
                row = json.loads(row.decode("utf-8"))
            ms, event = _parse(row, previous)
        except (ValueError, TypeError, KeyError, RecursionError):
            pass
        else:
            previous = ms
            yield ms, event
            continue
        raise ValueError(f"第 {number} 行演示事件无效")
