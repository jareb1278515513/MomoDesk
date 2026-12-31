from contextlib import ExitStack
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import pytest

from momodesk import hook, inbox, runtime, usb
from momodesk.live import snapshot
from momodesk.monitor import Monitor
from momodesk.preferences import Preferences
from momodesk.protocol import decode
from momodesk.state import Event, Task
from momodesk.trace import Trace


PORT = "/dev/cu.test"
ID = (*usb.BRIDGE, "paired")
PREFS = Preferences().choose(PORT, {PORT: ID})


class FakePort:
    reply = b""
    closed = False

    def write(self, raw):
        self.last = decode(raw)
        return len(raw)

    def read(self, n):
        data, self.reply = self.reply[:n], self.reply[n:]
        return data

    def close(self):
        self.closed = True


def test_paired_only_ack_lost_and_renamed(monkeypatch):
    board = runtime.Board()
    connected, ports = {}, []
    factory = usb.Usb

    def open_port(path):
        port = FakePort()
        ports.append(port)
        return port

    monkeypatch.setattr(usb, "candidates", lambda: connected.copy())
    monkeypatch.setattr(usb, "Usb", lambda path: factory(path, usb.candidates, open_port))
    frame = snapshot(Task("running", "T1", active=1), "cat", 90)
    assert board.send(PREFS, frame, 0) == "等待原板"
    connected[PORT] = (*usb.BRIDGE, "other")
    assert board.send(PREFS, frame, 1) == "等待原板" and not ports
    connected[PORT] = ID
    assert board.send(Preferences(), frame, 2) == "请选择设备" and not ports
    assert board.send(PREFS, frame, 3) == "等待设备回传"
    ports[-1].reply = (b"MOMO seq=1 state=0 pet=0 page=0 bl=90 plays=0 fps10=120 psram=1 missing=0\n"
                       b"MOMO light seq=1 enabled=1 on=1\n")
    assert board.send(PREFS, frame, 4) == "已连接"
    assert board.trace.last_light == (1, 1, 1)
    assert board.send(PREFS, frame, 10) == "等待设备回传"
    assert "重新连接" in board.send(PREFS, frame, 14) and ports[0].closed
    connected.clear()
    connected[PORT+"2"] = ID
    assert board.send(PREFS, frame, 15) == "等待设备回传"
    assert len(ports) == 2 and ports[1].last["seq"] == 1 and board.trace.last_light is None
    assert ports[0].last["sid"] != ports[1].last["sid"]
    connected.clear()
    assert board.send(PREFS, frame, 16) == "等待原板" and ports[1].closed


def test_no_write_if_identity_changes_between_scans(monkeypatch):
    monkeypatch.setattr(usb, "candidates", lambda: {PORT: ID})
    monkeypatch.setattr(usb, "Usb", lambda _: SimpleNamespace(identity=(*usb.BRIDGE, "other")))
    assert runtime.Board().send(PREFS, {}, 0) == "设备身份不符"


def test_light_accepts_only_matching_boolean_and_session():
    port = FakePort()
    link = SimpleNamespace(port=port, session=SimpleNamespace(seq=1),
                           last=dict(snapshot(Task("unknown"), "cat", 90), light=False))
    trace = Trace(quiet=True)
    port.reply = b"ESP-ROM:esp32s3\nMOMO light seq=1 enabled=0 on=0\nMOMO light seq=1 enabled=0 on=1\n"
    trace.board(link)
    assert (trace.light_matches, trace.mismatches, trace.boots) == (1, 1, 1)


@pytest.fixture
def isolated(monkeypatch):
    # Darwin 的 sockaddr_un 路径上限不足以容纳默认 pytest 目录。
    with TemporaryDirectory(dir="/tmp") as tmp:
        yield prepare(Path(tmp)/"s", monkeypatch)


def prepare(path, monkeypatch):
    monkeypatch.setattr(inbox, "endpoint", lambda: path)
    monkeypatch.setattr(usb, "candidates", lambda: {})
    monkeypatch.setattr(Monitor, "start", lambda self, stop: None)
    return path


def test_failure_dismiss_does_not_clear_waiting(isolated):
    with ExitStack() as stack:
        observer = runtime.Observer(Preferences(), stack)
        for kind, turn in [("start", "a"), ("failed", "a"), ("start", "b"), ("wait", "b")]:
            observer.tasks.update(0, Event(kind, turn, request="q", source="hooks"))
        task, _ = observer.tick(observer.started+1, Preferences(), ["T2", "T1"])
        assert task.state == "waiting" and task.waiting == 1 and task.id == "T2"
        assert [r.id for r in observer.tasks.rows()] == ["T2"]


def wait_for(condition):
    end = time.monotonic() + 4
    while not condition():
        assert time.monotonic() < end
        time.sleep(.03)


def test_runtime_shutdown_wake_and_busy_socket(isolated):
    app = runtime.Runtime(Preferences())
    with inbox.listen():
        app.start()
        wait_for(lambda: "已占用" in app.view.connection)
    try:
        wait_for(isolated.is_socket)
        body = b'{"hook_event_name":"UserPromptSubmit","session_id":"abc","turn_id":"one"}'
        hook.forward(body, isolated)
        wait_for(lambda: app.view.task.active == 1)
        app.commands.put(("prefs", replace(app.prefs, pet="neon", brightness=55, page="performance")))
        wait_for(lambda: app.view.page == "performance")
        assert app.view.task.id == "T1" and app.view.task.active == 1
        app.commands.put(("sleep", None))
        wait_for(lambda: app.view.connection == "休眠中" and not isolated.exists())
        app.commands.put(("wake", None))
        wait_for(lambda: isolated.is_socket() and app.view.page == "performance")
        assert app.view.task.state == "unknown" and app.view.task.id is None
    finally:
        app.close()
    assert not isolated.exists() and not app.worker.is_alive()
