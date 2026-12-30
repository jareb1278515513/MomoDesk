import hashlib
import json
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
import time

import pytest

from momodesk import hook, inbox, server
from momodesk.state import Event, Tasks
from momodesk.verify import Target, Verifier


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def test_optional_private_endpoint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = Path("m/events.sock")
    row = dict(hook_event_name="UserPromptSubmit", session_id="private-session",
               turn_id="private-turn", prompt="private-message")
    events = []
    with inbox.listen(path, verify=True) as sock:
        with pytest.raises(BlockingIOError), inbox.listen(path):
            pass
        hook.forward(json.dumps(row), path)
        event = inbox.receive(sock, lambda *pair: events.append(pair))
        assert events == [(event, row["session_id"])]
        assert "private" not in str(vars(event))
        hook.forward(json.dumps(dict(row, hook_event_name="Stop")), path)
        assert inbox.receive(sock).kind == "Stop"
        assert len(events) == 1
    assert not path.with_suffix(".verify").exists()
    with inbox.listen(path) as sock:
        hook.forward(json.dumps(row), path)
        assert inbox.receive(sock) == event
        assert not path.with_suffix(".verify").exists()


def test_reject_invalid_registration():
    row = ["start", digest("real"), digest("turn"), "wrong"]
    sock = SimpleNamespace(recv=lambda _: json.dumps(row).encode())
    assert inbox.receive(sock, pytest.fail) is None
    row[3] = "real"
    assert inbox.receive(sock) is None


START = Event("start", digest("turn"), session=digest("session"), source="hooks")


class Client:
    def primary(self, key):
        return key == "session"

    def __init__(self, **values):
        self.row = dict(id="turn", status="completed", startedAt=101, completedAt=103,
                        itemsView="notLoaded", items=[])
        self.row.update(values)

    def call(self, method, params):
        assert method == "thread/turns/list"
        assert params == dict(threadId="session", itemsView="notLoaded", limit=4, sortDirection="desc")
        return {"data": [self.row]}


@pytest.mark.parametrize("values,expected", [
    ({}, "completed"), (dict(status="failed"), "failed"),
    (dict(status="interrupted", completedAt=None), "pending"),
    (dict(status="interrupted"), "uncertain"), (dict(id="other"), "unmatched"),
    (dict(completedAt=None), "incomplete"), (dict(completedAt=99), "conflict"),
    (dict(startedAt=10), "completed"), (dict(error={"message": "secret"}), "conflict"),
    (dict(completedAt=True), "conflict"), (dict(completedAt=10**12), "conflict"),
    (dict(startedAt=5, completedAt=50), "conflict"),
])
def test_checked_only_matching_terminal(values, expected):
    target = Target(START, "session", since=100)
    assert target.sample(Client(**values))[0] == expected
    with pytest.raises(server.Unavailable):
        target.sample(Client(items=["private"]))
    assert "session" not in repr(target)


def test_verified_flags_and_resumption(monkeypatch):
    target = Target(START, "session", since=100)
    client = Client(status="inProgress", completedAt=None)
    client.loaded = lambda: ["session"]
    client.latest = lambda k: ("turn", "inProgress")
    worker = Verifier.__new__(Verifier)
    worker.targets, worker.output = {}, Queue()
    worker._track(target)
    tasks = Tasks("hooks")
    tasks.update(0, START)
    for i, flags in enumerate([{"waitingOnApproval", "waitingOnUserInput"},
                               {"waitingOnUserInput"}, set()]):
        client.status = lambda k: ("active", flags)
        worker._update(target, *target.sample(client))
        while event := worker.poll():
            result = tasks.update(i+1, event)
        assert result.state == ("waiting" if flags else "running")
    monkeypatch.setattr(time, "time", lambda: 223)
    worker._update(target, "completed", 103)
    assert tasks.update(123000, worker.poll()).state == "idle"
    assert tasks.notices == 0 and not worker.targets


def test_stop_continuation_and_interrupt_retire_queries():
    target = Target(START, "session")
    worker = Verifier.__new__(Verifier)
    worker.targets = {}
    worker._track(target)
    for kind in ("Stop", "attempt", "stopped"):
        worker._track(Event(kind, START.turn, session=START.session, source="hooks"))
        assert (target.retire is not None) == (kind == "Stop")
    assert not worker.targets


def test_failed_and_missing_sources_are_isolated():
    target = Target(START, "session", flags={"waitingOnApproval"})
    worker = Verifier.__new__(Verifier)
    worker.targets, worker.output = {}, Queue()
    worker._track(target)
    tasks = Tasks("hooks")
    tasks.update(0, START)
    tasks.update(1, Event("start", "other", session="other", source="hooks"))
    worker._update(target, "unavailable", None)
    assert worker.poll().kind == "check_unavailable"
    assert tasks.update(2, worker.poll()).id == "T2"
    worker._update(target, "failed", time.time())
    state = tasks.update(3, worker.poll())
    assert state.state == "failed" and state.active == 1 and state.notice is None
    assert not worker.targets


def test_integrated_verify_loop(monkeypatch, tmp_path, capsys):
    from contextlib import nullcontext
    from threading import Thread
    from momodesk.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", ".")
    class InstantResult(Client):
        def call(self, method, params):
            # 模拟收到请求后才结束，避免在套接字启动前就生成上一秒的终态。
            self.row["completedAt"] = int(time.time())
            return super().call(method, params)

    client = InstantResult(startedAt=int(time.time()))
    monkeypatch.setattr(server, "connect", lambda: nullcontext(client))
    monkeypatch.setattr(server, "Metadata", lambda conn: conn)

    def send():
        end = time.monotonic() + 1
        while time.monotonic() < end:
            if hook.endpoint().with_suffix(".verify").is_socket():
                raw = json.dumps(dict(hook_event_name="UserPromptSubmit", session_id="session",
                                      turn_id="turn", prompt="sensitive"))
                hook.forward(raw, hook.endpoint())
                return
            time.sleep(0.01)

    thread = Thread(target=send)
    thread.start()
    assert main(["trace", "--no-metrics", "--verify", "--seconds", "2"]) == 0
    thread.join(timeout=1)
    out = capsys.readouterr().out
    assert "T1 completed" in out and "completed=1" in out
    assert all(item not in out for item in ("sensitive", "session", digest("turn")))
    assert not hook.endpoint().with_suffix(".verify").exists()
