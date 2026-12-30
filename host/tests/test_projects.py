import json
from pathlib import Path

import pytest

from momodesk import hook, inbox, live
from momodesk.dashboard import Dashboard, table
from momodesk.protocol import Session, InvalidFrame, decode, encode
from momodesk.state import Event, Tasks


def test_project_aliases(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    local = tmp_path / "projects.local.json"
    assert hook.project_alias(str(tmp_path / "code/ESP32/host"), local) == "ESP32"
    assert hook.project_alias(str(tmp_path / "MyLifeOS/02 项目"), local) == "MyLifeOS"
    assert hook.project_alias(str(tmp_path / "MyLifeOS2"), local) is None
    assert hook.project_alias(str(tmp_path / "MyLifeOS/../private"), local) is None
    local.write_text(json.dumps({"~/work": "Work", "~/work/python": "Python-3_11"}))
    assert hook.project_alias(str(tmp_path / "work/python/tests"), local) == "Python-3_11"
    assert hook.project_alias(str(tmp_path / "work/python2"), local) == "Work"
    for invalid in ("{}", "[]", "invalid", '{"~/work":"path/to/file"}'):
        local.write_text(invalid)
        assert hook.project_alias(str(tmp_path / "work"), local) is None


@pytest.mark.parametrize("verify", [True, False])
def test_hook_maps_project_without_path(tmp_path, monkeypatch, verify):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    data = dict(session_id="session", turn_id="turn", hook_event_name="UserPromptSubmit",
                cwd=str(tmp_path / "code/ESP32/private"), prompt="sensitive")
    path = Path("m/s")
    registrations = []
    with inbox.listen(path, verify=verify) as sock:
        hook.forward(json.dumps(data), path)
        raw = sock.recv(513)
        assert b"private" not in raw and b"sensitive" not in raw and b"/" not in raw
        assert (b"session" in raw) == verify
        hook.forward(json.dumps(data), path)
        event = inbox.receive(sock, lambda *v: registrations.append(v))
        assert event.project == "ESP32" and len(registrations) == int(verify)
        task = Tasks("hooks").update(0, event)
        packet = Session().packet(live.snapshot(task, "cat", 60))
        assert decode(packet)["task"]["project"] == "ESP32"
        assert all(key not in packet for key in (b"session", b"private", b"turn", b"sensitive"))


@pytest.mark.parametrize("bad", ["/Users/private", "a"*13, "a b", "中文", "_x", "-x", "", 9, [], "x\n"])
def test_project_field_whitelist(bad, samples):
    samples[0]["task"]["project"] = bad
    with pytest.raises(InvalidFrame):
        encode(samples[0])
    sock = type("Sock", (), {"recv": lambda self, size: json.dumps(
        ["start", "a"*64, "b"*64, {"project": bad}]).encode()})()
    assert inbox.receive(sock, pytest.fail) is None


def test_rows_follow_priority_retire_and_keep_project():
    tasks = Tasks("hooks")

    def send(ms, kind, turn, project=None):
        return live.apply(tasks, ms, Event(kind, turn, "approval", source="hooks", project=project))

    send(0, "start", "a", "ESP32")
    send(100, "start", "b", "MyLifeOS")
    send(200, "start", "c", "Python")
    assert send(300, "permission", "b").state == "running"
    task = send(5100, "wait", "b")
    assert task.project == "MyLifeOS" and task.id == "T2"
    rows = tasks.rows()
    assert [r.id for r in rows] == ["T2", "T1", "T3"]
    view = table(task, rows)
    assert "运行 2" in view and "等待 1" in view and "00:00:05" in view
    assert "› T2" in view and "等待确认" in view
    assert "还有 2 项" in table(task, rows, limit=1)
    assert send(5200, "start", "b", "Other").project == "MyLifeOS"
    assert send(5300, "wait", "c").waiting == 2
    assert send(5400, "resolve", "b").project == "Python"
    assert send(5500, "resolve", "c").project == "ESP32"
    assert send(5600, "completed", "b").project == "ESP32"
    assert [r.id for r in tasks.rows()] == ["T1", "T3"]
    assert send(5700, "failed", "c").project == "Python"
    assert send(5800, "seen", "c").id == "T1"
    assert send(6000, "completed", "a").project == "ESP32"
    assert tasks.update(126000).project is None and tasks.rows() == []


def test_dashboard_refreshes_and_restores_terminal(capsys):
    tasks = Tasks()
    task = tasks.update(0, Event("start", "a", project="ESP32"))
    panel = Dashboard()
    panel.tty = True
    with pytest.raises(KeyboardInterrupt), panel.screen():
        panel.update(tasks, task, "仅 Mac")
        panel.update(tasks, task, "仅 Mac")
        panel.update(tasks, tasks.update(1000), "仅 Mac")
        raise KeyboardInterrupt
    out = capsys.readouterr().out
    assert out.count("ESP32") == 2 and "00:00:01" in out
    assert out.endswith("\033[?25h\033[?1049l")


def test_cli_live_hooks_with_isolated_home(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    from threading import Thread
    import time
    from momodesk.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", ".")
    env = {**os.environ, "HOME": "."}
    cmd = [sys.executable, "-I", "-S", hook.__file__]

    def produce():
        end = time.monotonic() + 2
        while not hook.endpoint().is_socket() and time.monotonic() < end:
            time.sleep(.01)
        for name, turn, cwd in [("UserPromptSubmit", "1", "/private/one"),
                                ("UserPromptSubmit", "2", "/private/two"),
                                ("PreToolUse", "2", "/private/two")]:
            data = dict(session_id="session", turn_id=turn, hook_event_name=name, cwd=cwd,
                        tool_name="request_user_input", tool_use_id="q")
            subprocess.run(cmd, input=json.dumps(data).encode(), env=env, check=True, timeout=2)

    updates = []
    monkeypatch.setattr(Dashboard, "update",
                        lambda self, tasks, task, info: updates.append(table(task, tasks.rows())))
    worker = Thread(target=produce)
    worker.start()
    assert main(["live", "--source", "hooks", "--seconds", "2"]) == 0
    worker.join(timeout=2)
    assert not worker.is_alive() and "› T2" in updates[-1] and "等待 1" in updates[-1]
    assert "T1" in updates[-1] and "private" not in updates[-1]
    assert not hook.endpoint().exists()
