from dataclasses import replace
from queue import Queue
import time

import pytest

from momodesk.dashboard import table
from momodesk.live import snapshot
from momodesk.state import Event, Tasks
from momodesk.verify import Target, Verifier


START = Event("start", "first", session="one", source="hooks")


def observer():
    worker = Verifier.__new__(Verifier)
    worker.targets, worker.output = {}, Queue()
    target = Target(START, "one")
    worker._track(target)
    tasks = Tasks("hooks")
    tasks.update(0, START)
    return worker, target, tasks


@pytest.mark.parametrize("failure", ["unmatched", "unavailable"])
def test_only_continuous_negative_checks_degrade_one_task(monkeypatch, failure):
    worker, target, tasks = observer()
    tasks.update(0, replace(START, session="two"))

    def poll(seconds, reason):
        monkeypatch.setattr(time, "monotonic", lambda: seconds)
        worker._update(target, reason, set() if reason == "active" else None)
        while event := worker.poll():
            tasks.update(seconds * 1000, event)
        return tasks.update(seconds * 1000)

    assert poll(0, failure).active == 2
    assert poll(29, failure).active == 2
    assert poll(30, "pending").active == 2
    assert poll(3600, "pending").active == 2
    assert tasks.rows()[0].quiet_s == 3600
    poll(3601, failure)
    attempt = replace(START, kind="attempt")
    worker._track(attempt)
    tasks.update(3630000, attempt)
    assert poll(3631, failure).active == 2
    assert poll(3660, failure).active == 2
    state = poll(3661, failure)
    assert state.id == "T2" and state.active == 1
    assert "核验中断" in table(state, tasks.rows())
    assert tasks.rows()[1].quiet_s == 31 and tasks.notices == 0
    assert poll(3662, "active").active == 2
    assert tasks.rows()[0].quiet_s == 32
    assert worker.targets


def test_degraded_wait_keeps_independent_hook_question():
    worker, target, tasks = observer()
    tasks.update(10, replace(START, kind="question", request="call"))
    worker._update(target, "active", {"waitingOnApproval"})
    while event := worker.poll():
        state = tasks.update(1000, event)
    assert "回答+审批" in table(state, tasks.rows())
    assert state.waiting == 1
    assert "detail" not in snapshot(state, "cat", 60)["task"]
    worker._update(target, "unavailable", None)
    while event := worker.poll():
        state = tasks.update(4000, event)
    assert state.waiting == 1 and tasks.rows()[0].detail == "回答"
    assert tasks.rows()[0].quiet_s == 3
    assert tasks.update(4500, replace(START, kind="question_end", request="call")).state == "running"


def test_hard_terminal_after_degradation_and_subtask_filter():
    _, _, tasks = observer()
    tasks.update(100, replace(START, kind="attempt", turn="child", child=True))
    tasks.update(200, replace(START, kind="start", turn="child", child=True))
    assert len(tasks.rows()) == 1
    assert tasks.update(500, replace(START, kind="permission")).waiting == 0
    assert tasks.update(32000, replace(START, kind="check_degraded")).state == "unknown"
    assert tasks.update(33000, replace(START, kind="completed", age_ms=3000)).state == "completed"
    assert tasks.rows()[0].quiet_s == 3
    assert tasks.update(34000, replace(START, kind="attempt")).state == "completed"
    assert tasks.update(150000).state == "idle" and tasks.notices == 1
