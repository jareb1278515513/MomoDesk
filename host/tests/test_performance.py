from types import SimpleNamespace

import pytest

from momodesk import live
from momodesk.cli import main
from momodesk.device import VirtualDevice
from momodesk.monitor import Monitor, Reading
from momodesk.protocol import Session
from momodesk.state import Event, Task, Tasks
from momodesk.trace import Trace


def data(cpu=0, mail=None):
    return Reading(dict(cpu=cpu, ram=None, battery=None),
                   dict(wechat=None, mail=mail, messages=None), {})


@pytest.mark.parametrize("state", ["idle", "unknown"])
def test_auto_skips_missing_and_keeps_zero(state):
    task = Task(state)
    pages = live.Pages("auto")
    assert pages.select(0, task, data()) == "codex"
    assert pages.select(9.99, task, data()) == "codex"
    assert pages.select(10, task, data()) == "performance"
    assert pages.select(20, task, data()) == "codex"
    assert pages.select(30, task, data(None, 0)) == "unread"
    assert pages.select(31, task, data(None)) == "codex"
    for state in ["running", "completed", "stopped", "waiting", "failed"]:
        assert pages.select(42, Task(state), data()) == "codex"
    assert pages.select(62, task, data()) == "codex"


@pytest.mark.parametrize("pet", ["cat", "neon"])
@pytest.mark.parametrize("page", ["performance", "unread", "codex"])
def test_fixed_page_preemption_and_return(pet, page):
    tasks, pages, session, device = Tasks(), live.Pages(page), Session(), VirtualDevice()
    scene = [
        (Event("start", "a"), "running", page),
        (Event("start", "b"), "running", page),
        (Event("wait", "b", "q"), "waiting", "codex"),
        (Event("completed", "a"), "waiting", "codex"),
        (Event("resolve", "b", "q"), "running", page),
        (Event("failed", "b"), "failed", "codex"),
        (Event("seen", "b"), "idle", page),
    ]
    for n, (event, state, expected) in enumerate(scene):
        task = tasks.update(n*1000, event)
        selected = pages.select(n, task, data())
        frame = live.snapshot(task, pet, 60, page=selected, reading=data())
        device.feed(session.packet(frame), n*1000)
        assert device.state == state and device.frame["page"] == expected
        if n == 3:
            assert task.waiting == task.completed == 1
    device.tick(16000)
    assert device.state == "offline" and device.frame is None


def test_trace_performance_and_wrong_cpu(capsys):
    report = b"MOMO seq=1 state=7 pet=0 page=1 bl=60 plays=0 fps10=0 psram=0 missing=0\n"
    values = b"MOMO perf seq=1 cpu=0 ram=-1 battery=-1 power=0 used=0 total=0 samples=0\n"
    chunks = iter([report + values[:6], values[6:], values.replace(b"cpu=0", b"cpu=1")])
    frame = live.snapshot(Task("unknown"), "cat", 60, page="performance", reading=data())
    link = SimpleNamespace(last=frame, session=SimpleNamespace(seq=1),
                           port=SimpleNamespace(read=lambda _: next(chunks)))
    trace = Trace()
    for _ in range(3):
        trace.board(link)
    assert trace.matches == trace.perf_matches == trace.mismatches == 1
    assert "performance" in capsys.readouterr().out


def test_mac_without_hooks_or_dock(monkeypatch, capsys):
    def fake_start(self, stop):
        assert set(self.sources) == {"cpu", "ram", "battery"}
        self.sample("cpu", 2, lambda: 32)
        self.sample("ram", 2, lambda: (75, 12288, 16384))
    monkeypatch.setattr(Monitor, "start", fake_start)
    monkeypatch.setattr(live.sys.stdout, "isatty", lambda: False)
    assert main(["live", "--source", "mac", "--seconds", "1"]) == 0
    out = capsys.readouterr().out
    assert "CPU 32%" in out and "内存 75%" in out and "角标" not in out
    with pytest.raises(SystemExit):
        main(["live", "--source", "mac", "--page", "unread"])


def test_mac_dashboard_avoids_task_counts(capsys):
    from momodesk.dashboard import Dashboard
    panel = Dashboard()
    panel.tty = True
    panel.monitor = "CPU 42%  内存 61%"
    panel.performance("仅 Mac")
    panel.performance("仅 Mac")
    out = capsys.readouterr().out
    assert out.count("CPU 42%") == 1 and "内存 61%" in out and "等待" not in out


def test_missing_performance_report_fails_trace(monkeypatch):
    def send(value, now):
        link.last = value
    line = b"MOMO seq=1 state=7 pet=0 page=1 bl=60 plays=0 fps10=0 psram=0 missing=0\n"
    link = SimpleNamespace(close=lambda: None, send=send, sent=1, session=SimpleNamespace(seq=1),
                           port=SimpleNamespace(read=lambda _: line))
    monkeypatch.setattr(live, "Usb", lambda _: link)
    monkeypatch.setattr(Monitor, "start", lambda self, stop: None)
    monkeypatch.setattr(live, "time", SimpleNamespace(monotonic=iter([0, 1]).__next__))
    assert main(["trace", "--source", "mac", "--seconds", "1", "--port", "test"]) == 1
