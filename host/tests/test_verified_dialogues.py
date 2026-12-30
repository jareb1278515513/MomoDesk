"""桌面并发、未核实候选和缺少结束事件的轮次。"""
from dataclasses import replace
from hashlib import sha256
import json
from queue import Queue

import pytest

from momodesk.dashboard import table
from momodesk.live import snapshot
from momodesk.server import Metadata
from momodesk.state import Event, Tasks
from momodesk.verify import Target, Verifier


def start(session, turn="turn", project="MyLifeOS"):
    return Event("start", sha256(turn.encode()).hexdigest(), source="hooks",
                 session=sha256(session.encode()).hexdigest(), project=project)


def check(tasks, ms, event, kind="check_pending", latest=True):
    return tasks.update(ms, replace(event, kind=kind, latest=latest))


def test_candidates_never_inflate_counts_or_preempt_completion():
    tasks = Tasks("hooks", verify=True, recover=True)
    esp, project, extra = start("a", project="ESP32"), start("b"), start("c")
    for event in (esp, project, extra):
        assert tasks.update(0, event).active == 0
    check(tasks, 100, esp)
    assert check(tasks, 200, project).active == 2
    for kind in ("check_unmatched", "attempt", "check_unavailable", "check_degraded"):
        assert tasks.update(31000, replace(extra, kind=kind)).active == 2
        assert len(tasks.rows()) == 2
    assert check(tasks, 32000, esp, "completed").active == 1
    result = check(tasks, 33000, project, "completed")
    assert result.state == "completed" and result.active == 0
    for kind in ("Stop", "uncertain", "excluded", "attempt"):
        assert tasks.update(34000, replace(extra, kind=kind)).state == "completed"
    assert tasks.update(153000).state == "idle" and tasks.rows() == []
    assert tasks.notices == 1


def test_confirmed_latest_replaces_only_previous_turn_of_same_conversation():
    tasks = Tasks("hooks", verify=True, recover=True)
    one, two, next_one = start("one"), start("two"), start("one", "new")
    for event in (one, two):
        tasks.update(0, event)
    for event in (one, two):
        check(tasks, 10, event)
    for event in (one, two):
        tasks.update(20, replace(event, kind="question", request="q"))
    assert tasks.update(30, next_one).waiting == 2
    assert check(tasks, 40, one, "check_active").waiting == 2
    state = check(tasks, 50, next_one)
    assert (state.active, state.waiting, state.id) == (2, 1, "T2")
    assert [(r.id, r.conversation) for r in tasks.rows()] == [("T2", "C2"), ("T3", "C1")]
    assert "C1" in table(state, tasks.rows())
    assert "C1" not in json.dumps(snapshot(state, "cat", 60))
    for kind in ("attempt", "check_active", "completed", "Stop"):
        assert check(tasks, 60, one, kind) == state
    assert check(tasks, 70, two, "completed").id == "T3"
    assert check(tasks, 80, next_one, "completed").state == "completed"
    assert tasks.notices == 1


@pytest.mark.parametrize("kind", ["Stop", "check_degraded", "uncertain"])
def test_old_unknown_does_not_block_rest_or_refresh_timer(kind):
    tasks = Tasks("hooks", verify=True)
    a, b = start("a"), start("b")
    for event in (a, b):
        tasks.update(0, event)
    for event in (a, b):
        check(tasks, 20, event)
    tasks.update(100, replace(a, kind=kind))
    assert len(tasks.rows()) == 2
    check(tasks, 200, b, "completed")
    if kind == "Stop":
        tasks.update(30100, replace(a, kind="uncertain"))
    assert tasks.update(30100).state == "completed"
    assert len(tasks.rows()) == 1
    assert tasks.update(120200).state == "idle"
    assert tasks.notices == 1
    assert check(tasks, 120300, a, "completed").state == "completed"


def test_unknown_without_any_confirmed_result_stays_unknown_without_stale_row():
    tasks = Tasks("hooks", verify=True)
    a = start("a")
    tasks.update(0, a)
    check(tasks, 1, a)
    tasks.update(10, replace(a, kind="Stop"))
    assert tasks.update(30010).state == "unknown" and not tasks.rows()
    assert tasks.update(40000, replace(a, kind="attempt")).state == "running"
    assert tasks.update(4000000).active == 1


@pytest.mark.parametrize("extra", [
    {"source": {"subAgent": {"thread_spawn": {}}}}, {"agentRole": "reviewer"},
    {"parentThreadId": "parent"}, {"source": "internal"},
])
def test_not_loaded_primary_allowed_but_children_excluded_before_turn_lookup(extra):
    meta = Metadata.__new__(Metadata)
    thread = {"id": "key", "source": "vscode", "status": {"type": "notLoaded"}, "turns": []}
    def call(method, params):
        assert method == "thread/read" and params == {"threadId": "key", "includeTurns": False}
        return {"thread": thread}
    meta.call = call
    assert meta.primary("key")
    thread.update(extra)
    target = Target(start("key"), "key")
    assert target.sample(meta) == ("excluded", None)


def test_historical_nonterminal_is_retired_without_a_notice():
    target = Target(start("session"), "session", primary=True)
    class Client:
        def call(self, method, params):
            return {"data": [dict(id=key, status="interrupted", itemsView="notLoaded")
                             for key in ("new", "turn")]}
    worker = Verifier.__new__(Verifier)
    worker.targets, worker.output = {}, Queue()
    worker._track(target)
    worker._update(target, *target.sample(Client()))
    event = worker.poll()
    assert event.kind == "superseded" and not worker.targets
    tasks = Tasks("hooks", verify=True)
    tasks.update(0, target.start)
    check(tasks, 1, target.start)
    assert tasks.update(2, event).active == 0 and not tasks.rows() and tasks.notices == 0


def test_delayed_metadata_admits_real_question_without_fabricating_a_reply():
    event = start("fresh")
    tasks = Tasks("hooks", verify=True)
    tasks.update(0, event)
    tasks.update(31000, replace(event, kind="check_degraded"))
    tasks.update(32000, replace(event, kind="question", request="q"))
    assert not tasks.rows()
    state = check(tasks, 33000, event)
    assert state.active == state.waiting == 1
    assert state.elapsed_s == 33
    assert tasks.update(34000, replace(event, kind="question_end", request="q")).state == "running"


def test_unmatched_candidates_cannot_exhaust_all_slots():
    worker = Verifier.__new__(Verifier)
    worker.targets, worker.output = {}, Queue()
    for n in range(64):
        worker._track(Target(start(str(n)), str(n), degraded=True, matched=n == 0))
    worker._track(Target(start("new"), "new"))
    assert len(worker.targets) == 64
    assert {t.key for t in worker.targets.values()} >= {"0", "new"}
    worker._track(Target(start("0", "another"), "0"))
    replacement = list(worker.targets.values())[-1]
    replacement.latest = True
    worker._update(replacement, "pending", None)
    assert len(worker.targets) == 63
    assert sum(t.key == "0" for t in worker.targets.values()) == 1
