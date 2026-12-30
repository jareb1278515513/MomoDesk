from dataclasses import replace
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import termios
import time

import pytest

from momodesk import hook
from momodesk.dashboard import Dashboard
from momodesk.state import Event, Tasks
from momodesk.verify import Target, Verifier


START = Event("start", "turn", source="hooks")


def enter(panel, tasks, raw):
    for key in raw:
        panel.keypress(bytes([key]), tasks)
    return panel.keypress(b"\n", tasks)


@pytest.mark.parametrize("kind", ["failed", "Stop", "question", "attempt"])
def test_remove_only_requested_row_and_drop_late_callbacks(kind):
    panel, tasks = Dashboard(), Tasks("hooks")
    worker = Verifier.__new__(Verifier)
    worker.targets = {}
    worker._track(Target(START, "key"))
    tasks.update(0, START)
    tasks.update(1, replace(START, turn="other"))
    tasks.update(2, replace(START, kind=kind, request="q"))
    for command in (b"clear T0", b"clear T3", b"clear T1!", b"clear T01", b"clear all", b"clear T1\x15"):
        assert enter(panel, tasks, command) is None
        assert len(tasks.rows()) == 2
    removed = enter(panel, tasks, b"clear t2\x7f1")
    assert removed.kind == "dismiss" and tasks.closed(START)
    worker._track(removed)
    assert not worker.targets
    for late in ("start", "attempt", "question", "completed", "failed", "stopped"):
        task = tasks.update(10, replace(START, kind=late, request="q"))
        assert task.id == "T2" and task.active == 1 and tasks.notices == 0
    tasks.update(11, replace(START, turn="third"))
    assert [r.id for r in tasks.rows()] == ["T2", "T3"]


def test_failure_alert_is_once_per_turn_even_behind_a_wait(capsys):
    panel, tasks = Dashboard(), Tasks("hooks")
    panel.tty = True
    tasks.update(0, START)
    tasks.update(1, replace(START, kind="question", request="q"))
    task = tasks.update(2, replace(START, kind="failed", turn="other"))
    for ms in (2, 1002, 2002):
        panel.update(tasks, tasks.update(ms), "仅 Mac")
    out = capsys.readouterr().out
    assert task.state == "waiting" and out.count("\a") == 1 and "执行失败" in out
    tasks.dismiss("T1")
    assert tasks.update(3000).state == "failed"
    tasks.dismiss("T2")
    assert tasks.update(4000).state == "unknown" and tasks.notices == 0


def test_interactive_live_clears_locally_and_restores_terminal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", ".")
    monkeypatch.setenv("TERM", "xterm")
    cli = Path(sys.executable).with_name("momodesk")
    primary, terminal = pty.openpty()
    original = termios.tcgetattr(terminal)

    def wait_for(label):
        output = b""
        until = time.monotonic() + 3
        while label.encode() not in output:
            assert time.monotonic() < until
            if select.select([primary], [], [], .1)[0]:
                output += os.read(primary, 8192)

    try:
        with subprocess.Popen([cli, "live", "--no-metrics", "--source", "hooks", "--seconds", "6"],
                              stdin=terminal, stdout=terminal) as proc:
            try:
                wait_for("仅移除本地记录")
                hook.forward(json.dumps(dict(session_id="test", turn_id="one",
                                             hook_event_name="UserPromptSubmit")), hook.endpoint())
                wait_for("运行 1")
                os.write(primary, b"clear T1\n")
                wait_for("已移除 T1")
                proc.send_signal(2)
                assert proc.wait(timeout=3) == 0
            finally:
                if proc.poll() is None:
                    proc.terminate()
        restored = termios.tcgetattr(terminal)
        # macOS 从非规范模式切回时内核会设置瞬时 PENDIN 位。
        for attributes in (original, restored):
            attributes[3] &= ~getattr(termios, "PENDIN", 0)
        assert restored == original
        assert not hook.endpoint().exists()
    finally:
        os.close(primary)
        os.close(terminal)
