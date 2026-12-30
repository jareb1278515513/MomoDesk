import pytest

from momodesk.state import Event, Task, Tasks


def test_priority_and_earliest_unresolved_request():
    tasks = Tasks(known_idle=True)
    send = tasks.update
    assert send(0) == Task("idle")
    send(0, Event("start", "a"))
    send(0, Event("start", "b"))
    assert send(0) == Task("running", "T1", 2, 0, 0)
    send(100, Event("wait", "b", "1"))
    send(200, Event("wait", "a", "2"))
    send(300, Event("wait", "b", "3"))
    assert send(1100) == Task("waiting", "T2", 2, 2, 1)
    assert send(1200, Event("resolve", "b", "1")).id == "T1"
    assert send(1300, Event("failed", "a")) == Task("waiting", "T2", 1, 1, 1)
    assert send(2300, Event("resolve", "b", "3")) == Task("failed", "T1", 1, 0, 1)
    assert send(2400, Event("seen", "a")) == Task("running", "T2", 1, 0, 2)
    assert tasks.notices == 0


def test_identity_order_and_silence():
    send = Tasks().update
    assert send(0) == Task("unknown")
    send(0, Event("start", "a", seq=5))
    for event in [
        Event("failed", "a", child=True), Event("failed", "a", source="other"),
        Event("completed", "a", seq=4), Event("permission", "a", "r"),
        Event("resolve", "a", "r"), Event("tool_error", "a"),
    ]:
        assert send(100, event) == Task("running", "T1", 1, 0, 0)
    send(200, Event("wait", "a", "r", event_id="e"))
    send(300, Event("resolve", "a", "r"))
    send(400, Event("wait", "a", "r", event_id="e"))
    assert send(900000) == Task("running", "T1", 1, 0, 900)
    assert send(900000, Event("start", "a", session="b")).active == 2
    assert send(900001, Event("lost")) == Task("unknown", "T1", 0, 0, 900)
    assert send(900002, Event("idle")) == Task("idle")


@pytest.mark.parametrize(("state", "duration"), [("completed", 120_000), ("stopped", 3000)])
def test_frozen_terminal_and_exact_expiry(state, duration):
    tasks = Tasks()
    tasks.update(0, Event("start", "a"))
    result = Task(state, "T1", 0, 0, 1, "N1", completed=int(state == "completed"))
    assert tasks.update(1500, Event(state, "a")) == result
    for kind in (state, "start", "wait", "tool_error", "Stop"):
        assert tasks.update(1501, Event(kind, "a", "r")) == result
    assert tasks.update(1499 + duration) == result
    assert tasks.update(1500 + duration) == Task("idle")
    assert tasks.notices == 1


def test_simultaneous_results_and_hidden_notice():
    tasks = Tasks(known_idle=True)
    for name in "ab":
        tasks.update(0, Event("start", name))
    assert tasks.update(10, Event("completed", "a")).state == "running"
    assert tasks.notices == 0
    assert tasks.update(10, Event("completed", "b")) == Task("completed", "T2", 0, 0, 0, "N1", completed=2)
    assert tasks.update(20, Event("stopped", "c")).notice == "N2"
    tasks.update(21, Event("start", "d"))
    assert tasks.update(22, Event("failed", "d")).state == "failed"
    assert tasks.update(23, Event("seen", "d")).notice is None
    assert tasks.update(3020) == Task("idle")


@pytest.mark.parametrize("kind,expected", [
    ("start", "running"), ("wait", "waiting"), ("failed", "failed"),
    ("Stop", "unknown"), ("interrupted", "unknown"), ("lost", "unknown"),
    ("stopped", "stopped"),
])
def test_result_is_superseded_without_reappearing(kind, expected):
    tasks = Tasks()
    tasks.update(0, Event("start", "a"))
    assert tasks.update(100, Event("completed", "a")).notice == "N1"
    assert tasks.update(60_000, Event(kind, "b", "request")).state == expected
    assert tasks.update(60_001, Event("completed", "a")).state == expected
    assert tasks.update(64_000, Event("idle")).state != "completed"


def test_verified_completion_keeps_original_deadline_then_rests():
    tasks = Tasks("hooks")
    def send(ms, kind, turn="a", age_ms=0):
        return tasks.update(ms, Event(kind, turn, source="hooks", age_ms=age_ms))

    assert tasks.update(0) == Task("unknown")
    send(100, "start")
    assert send(2_100, "Stop").state == "unknown"
    completed = send(3_300, "completed", age_ms=1_200)
    assert completed == Task("completed", "T1", 0, 0, 2, "N1", completed=1)
    assert tasks.next_expiry() == 122_100
    assert send(10_100, "completed") == completed
    assert send(60_000, "idle") == completed
    assert tasks.update(122_099) == completed
    assert tasks.update(122_100) == Task("idle")
    assert tasks.next_expiry() is None
    assert send(122_101, "start", "b").state == "running"
    assert send(123_000, "completed", "b").notice == "N2"
    assert tasks.next_expiry() == 243_000
    assert send(123_001, "lost") == Task("unknown")
    assert tasks.update(300_000) == Task("unknown")


def test_weak_stop_continuation_and_unknown_interrupt():
    tasks = Tasks(known_idle=True)
    tasks.update(0, Event("start", "a"))
    assert tasks.update(100, Event("Stop", "a")).state == "unknown"
    assert tasks.update(1100, Event("start", "a")).elapsed_s == 1
    assert tasks.update(1200, Event("interrupted", "a")).state == "unknown"
    assert tasks.notices == 0
    with pytest.raises(ValueError):
        tasks.update(1)


def test_conflicting_terminal_cancels_notice_and_stays_frozen():
    tasks = Tasks(known_idle=True)
    tasks.update(0, Event("start", "a"))
    result = tasks.update(1100, Event("completed", "a", seq=10))
    assert tasks.update(1200, Event("failed", "a", seq=9)) == result
    unknown = Task("unknown", "T1", 0, 0, 1)
    assert tasks.update(2100, Event("failed", "a", seq=11)) == unknown
    assert tasks.update(3100, Event("start", "a")) == unknown
    assert tasks.notices == 1


def test_nonterminal_evidence_advances_order_without_creating_tasks():
    send = Tasks(known_idle=True).update
    assert send(0, Event("permission", "a", "r")) == Task("idle")
    assert send(0, Event("switch", "b")) == Task("idle")
    send(1, Event("start", "a", seq=1))
    send(2, Event("tool_error", "a", seq=3))
    assert send(3, Event("failed", "a", seq=2)) == Task("running", "T1", 1, 0, 0)


def test_oldest_unseen_failure_first():
    send = Tasks(known_idle=True).update
    send(0, Event("start", "a"))
    send(1, Event("start", "b"))
    send(2, Event("failed", "b"))
    assert send(3, Event("failed", "a")).id == "T2"
    assert send(4, Event("seen", "b")).id == "T1"
    assert send(5, Event("seen", "a")) == Task("idle")
