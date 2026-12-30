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
    assert main(["live", "--no-metrics", "--source", "hooks", "--seconds", "2"]) == 0
    worker.join(timeout=2)
    assert not worker.is_alive() and "› T2" in updates[-1] and "等待 1" in updates[-1]
    assert "T1" in updates[-1] and "private" not in updates[-1]
    assert not hook.endpoint().exists()


@pytest.mark.parametrize("tty", [False, True])
def test_finished_project_does_not_hide_other_work(tty, capsys):
    tasks = Tasks("hooks")
    panel = Dashboard()
    panel.tty = tty

    def send(ms, name, turn, age=0):
        event = Event(name, turn, source="hooks", project="ESP32", age_ms=age)
        task = live.apply(tasks, ms, event)
        panel.update(tasks, task, "仅 Mac")
        return task, capsys.readouterr().out

    for n, turn in enumerate("abc"):
        send(n, "start", turn)
    task, output = send(5000, "Stop", "a")
    assert task.id == "T2" and task.active == 2 and "最近完成" not in output
    task, output = send(6200, "completed", "a", 1200)
    assert "最近完成  T1  ESP32  用时 00:00:05" in output
    assert "› T2" in output and "T3" in output
    assert task.id == "T2" and task.state == "running" and tasks.notices == 0
    assert tasks.update(124999).active == 2 and tasks.recent_completion().id == "T1"
    task, output = send(125000, "tick", "a")
    assert "最近完成" not in output and "› T2" in output
    assert tasks.recent_completion() is None and tasks.notices == 0
    send(126000, "completed", "b")
    task, output = send(127000, "completed", "c")
    assert task.state == "completed" and task.active == 0 and "最近完成" not in output
    assert tasks.notices == 1


def test_manage_aliases_locally(tmp_path, monkeypatch, capsys):
    from momodesk.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    local = tmp_path / "projects.local.json"
    monkeypatch.setattr(hook, "CONFIG", local)
    child = Path("code/ESP32/子项目")
    child.mkdir(parents=True)
    assert main(["project", str(child)]) == 0 and not local.exists()
    assert "ESP32" in capsys.readouterr().out
    assert main(["project", str(child), "--set", "Sub"]) == 0
    assert "Sub" in capsys.readouterr().out
    assert local.stat().st_mode & 0o777 == 0o600
    assert main(["project", str(child), "--set", "Updated"]) == 0
    assert hook.project_alias(str(child.absolute() / "tests")) == "Updated"
    assert main(["project", str(child), "--remove"]) == 0
    assert hook.project_alias(str(child.absolute())) == "ESP32"
    assert main(["project", str(child), "--remove"]) == 1
    assert main(["project", "code/ESP32", "--set", "MomoDesk"]) == 0
    assert json.loads(local.read_bytes()) == {"~/code/ESP32": "MomoDesk", "~/MyLifeOS": "MyLifeOS"}
    assert str(tmp_path) not in capsys.readouterr().out


def test_alias_bad_inputs_leave_original_config(tmp_path, monkeypatch):
    from momodesk.cli import main

    monkeypatch.chdir(tmp_path)
    local = tmp_path / "projects.local.json"
    monkeypatch.setattr(hook, "CONFIG", local)
    for initial in (b"invalid", b"[]", b" " * 16385):
        local.write_bytes(initial)
        assert main(["project", "--set", "Test"]) == 1 and local.read_bytes() == initial
    local.write_bytes(b"{}")
    assert main(["project", "--set", "with space"]) == 2
    assert main(["project", "missing", "--set", "Test"]) == 2
    assert local.read_bytes() == b"{}"
    link = tmp_path / "link"
    link.symlink_to(local)
    monkeypatch.setattr(hook, "CONFIG", link)
    assert main(["project", "--set", "Test"]) == 1 and link.is_symlink()
    assert local.read_bytes() == b"{}"
