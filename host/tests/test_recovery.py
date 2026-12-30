from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from momodesk import hook, inbox
from momodesk.cli import main
from momodesk.live import snapshot
from momodesk.state import Tasks


ROW = dict(hook_event_name="PreModelRequest", session_id="private-session",
           turn_id="private-turn", cwd="/tmp/work", prompt="private-text")


@pytest.mark.parametrize("verify", [False, True])
def test_ordinary_observer_does_not_recover_or_get_session(tmp_path, monkeypatch, verify):
    monkeypatch.chdir(tmp_path)
    path = Path("m/s")
    with inbox.listen(path, verify=verify) as sock:
        hook.forward(json.dumps(ROW), path)
        assert b"private" not in sock.recv(513)
        hook.forward(json.dumps(ROW), path)
        event = inbox.receive(sock, pytest.fail)
        assert Tasks("hooks").update(0, event).active == 0


def test_restart_and_continuation_no_duplicate_or_fake_reply(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(hook, "project_alias", lambda cwd: "Work")
    path = Path("m/s")
    with inbox.listen(path, verify=True) as sock:
        hook.forward(json.dumps(dict(ROW, hook_event_name="UserPromptSubmit")), path)
        assert inbox.receive(sock, lambda *_: None).kind == "start"
    received = []
    with inbox.listen(path, verify=True, recover=True) as sock:
        assert path.with_suffix(".recover").stat().st_mode & 0o777 == 0o600
        tasks = Tasks("hooks", recover=True)
        assert tasks.update(0).state == "unknown"
        def send(ms, name):
            raw = dict(ROW, hook_event_name=name, tool_name="request_user_input_async", tool_use_id="call")
            hook.forward(json.dumps(raw), path)
            event = inbox.receive(sock, lambda *pair: received.append(pair), recover=True)
            assert "private" not in repr(event)
            return tasks.update(ms, event)

        task = send(1000, "PreModelRequest")
        assert task.active == 1 and task.project == "Work" and task.elapsed_s == 0
        assert tasks.rows()[0].detail == "接续"
        assert "private" not in json.dumps(snapshot(task, "cat", 60))
        send(2000, "PreToolUse")
        send(2100, "PostToolUse")
        assert send(3000, "PreModelRequest").waiting == 1
        task = send(4000, "UserPromptSubmit")
        assert task.waiting == 0 and task.active == 1 and task.id == "T1" and task.elapsed_s == 3
        assert send(5000, "Stop").state == "unknown"
        assert len(received) == 3 and all(k == ROW["session_id"] for _, k in received)
        assert tasks.update(5100, replace(received[0][0], kind="completed")).state == "completed"
        assert tasks.update(125100).state == "idle"
    assert not path.with_suffix(".recover").exists()


def test_recover_requires_explicit_mode_and_matching_lookup_key():
    with pytest.raises(SystemExit):
        main(["trace", "--recover"])
    with pytest.raises(ValueError), inbox.listen(recover=True):
        pass
    digest = sha256(b"private").hexdigest()
    row = ["attempt", digest, digest]
    sock = SimpleNamespace(recv=lambda n: json.dumps(row).encode())
    assert inbox.receive(sock, pytest.fail, recover=True) is None
    row.append("wrong")
    assert inbox.receive(sock, pytest.fail, recover=True) is None
    row[-1] = "private"
    assert inbox.receive(sock, pytest.fail) is None
