import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from momodesk import live, server
from momodesk.protocol import encode
from momodesk.state import Event, Tasks


@pytest.mark.parametrize("kind,expected", [
    ("turn.completed", "completed"), ("turn.failed", "failed"),
    ("Stop", "unknown"), ("error", "unknown"), ("item.completed", "unknown"),
])
def test_cli_events_ignore_item_and_errors(kind, expected):
    lines = [json.dumps({"type": t, "message": "private", "thread_id": "secret"})
             for t in ["thread.started", "turn.started", "error", "item.completed", kind]]
    tasks = Tasks("exec")
    states = [live.apply(tasks, n, event) for n, event in enumerate(live.exec_events(lines))]
    assert [s.state for s in states] == ["running", expected]
    value = live.snapshot(states[-1], "cat", 50)
    assert value["mode"] == "live"
    assert all(v is None for v in [*value["apps"].values(), *value["metrics"].values()])
    wire = encode(dict(value, seq=1, sid="defabc12", v=1, type="snapshot"))
    assert b"private" not in wire and b"secret" not in wire


CLI = Path(sys.executable).with_name("momodesk")


def test_exec_entry():
    raw = b'{"type":"turn.started"}\n{"type":"turn.completed","text":"hidden"}\n'
    result = subprocess.run([CLI, "live", "--no-metrics", "--source", "exec"], input=raw,
                            capture_output=True, check=True, timeout=5)
    assert b"completed T1" in result.stdout and b"hidden" not in result.stdout and not result.stderr


def test_exec_exit_with_open_pipe():
    with subprocess.Popen([CLI, "live", "--no-metrics", "--source", "exec", "--seconds", "1"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        proc.stdin.write(b'{"type":"turn.started"}\n{"partial":')
        proc.stdin.flush()
        assert proc.wait(timeout=5) == 0
        assert b"running T1" in proc.stdout.read() and not proc.stderr.read()


@pytest.mark.parametrize("seconds,minimum,maximum", [(0, 6, 8), (3, 3, 3)])
def test_fast_failure_survives_usb_startup(monkeypatch, seconds, minimum, maximum):
    frames = []
    clock = iter(range(20))

    def reader(queue):
        queue.put(Event("start", "1", source="exec"))
        queue.put(Event("failed", "1", source="exec"))
        queue.put(None)

    def send(value, now):
        frames.append((now, value["task"]["state"]))

    monkeypatch.setattr(live, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    monkeypatch.setattr(live, "_reader", reader)
    monkeypatch.setattr(live, "Usb", lambda _: SimpleNamespace(send=send, close=lambda: None, sent=1))
    args = SimpleNamespace(port="fake", pet="cat", brightness=60, seconds=seconds, source="exec")
    assert live.run(args) == 0
    assert minimum <= frames[-1][0] <= maximum
    assert frames[-1][1] == "failed"


def test_stop_hook_continuation_and_interrupt():
    tasks = Tasks("hooks")
    kinds = ["attempt", "start", "permission", "Stop", "attempt", "stopped", "attempt"]
    states = [live.apply(tasks, i, Event(k, "a", source="hooks")).state
              for i, k in enumerate(kinds)]
    assert states == ["unknown", "running", "running", "unknown", "running", "stopped", "stopped"]
    assert tasks.notices == 1


class Client:
    flags = set()
    state = "inProgress"
    turn = "primary"

    def loaded(self):
        return ["main", "child"]

    def status(self, key):
        if key == "main":
            return ("active" if self.state == "inProgress" else "idle", self.flags)

    def latest(self, key):
        assert key == "main"
        return self.turn, self.state


@pytest.mark.parametrize("terminal,expected", [
    ("completed", "completed"), ("failed", "failed"), ("interrupted", "unknown"),
])
def test_server_wait_resume_terminal(terminal, expected):
    client, monitor, tasks = Client(), server.Monitor(), Tasks("server")

    def update(now):
        for event in monitor.sample(client):
            tasks.update(now, event)
        return tasks.update(now)

    assert update(0).state == "running"
    client.flags = {"waitingOnApproval", "waitingOnUserInput"}
    assert update(100).waiting == 1
    client.flags = {"waitingOnUserInput"}
    assert update(200).state == "waiting"
    client.flags = set()
    assert update(300).state == "running"
    client.state = terminal
    assert update(400).state == expected
    assert tasks.notices == int(terminal == "completed")


def test_server_no_history_or_unrelated_success():
    monitor, client = server.Monitor(), Client()
    client.state = "completed"
    assert [e.kind for e in monitor.sample(client)] == ["idle"]
    client.state = "inProgress"
    monitor.sample(client)
    client.turn, client.state = "new", "completed"
    assert [e.kind for e in monitor.sample(client)] == ["interrupted"]
    client.loaded = lambda: []
    with pytest.raises(server.Unavailable):
        monitor.sample(client)


class Socket:
    def __init__(self):
        self.requests = []
        self.incoming = []

    def send(self, text):
        row = json.loads(text)
        self.requests.append(row)
        if "id" not in row:
            return
        results = {
            "initialize": {}, "thread/loaded/list": {"data": ["main"]},
            "thread/read": {"thread": {"id": "main", "source": "vscode",
                                       "status": {"type": "active", "activeFlags": []},
                                       "preview": "hidden", "turns": []}},
            "thread/turns/list": {"data": [{"id": "t", "status": "inProgress",
                                            "itemsView": "notLoaded", "items": []}]},
        }
        self.incoming.append({"id": row["id"], "method": "item/commandExecution/requestApproval"})
        self.incoming.append({"id": row["id"], "result": results[row["method"]]})

    def recv(self, timeout):
        return json.dumps(self.incoming.pop(0))


def test_read_only_rpc_no_approval_or_content():
    sock = Socket()
    client = server.Metadata(sock)
    assert [e.kind for e in server.Monitor().sample(client)] == ["start"]
    with pytest.raises(server.Unavailable):
        client.call("turn/start", {})
    assert [r["method"] for r in sock.requests] == [
        "initialize", "initialized", "thread/loaded/list", "thread/read", "thread/turns/list"]
    assert sock.requests[-2]["params"]["includeTurns"] is False
    assert sock.requests[-1]["params"]["itemsView"] == "notLoaded"
    assert "hidden" not in repr(sock.requests)
