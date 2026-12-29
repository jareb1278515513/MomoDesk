import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from momodesk import hook, inbox, live
from momodesk.state import Event, Tasks
from momodesk.trace import Trace


def question(name, call="private-call", tool="request_user_input", turn="private-turn"):
    return dict(hook_event_name=name, session_id="private-session", turn_id=turn,
                tool_name=tool, tool_use_id=call, tool_input={"questions": ["private-text"]},
                tool_response={"answers": ["private-answer"]})


def test_question_matcher():
    cfg = json.loads((Path(__file__).parents[1] / "examples/hooks.json").read_text())
    for name in ("PreToolUse", "PostToolUse"):
        pattern = cfg["hooks"][name][0]["matcher"]
        for tool in (*hook.QUESTION_TOOLS, "Bash", "request_user_input_extra", "mcp__request_user_input"):
            accepted = tool in hook.QUESTION_TOOLS
            assert bool(re.search(pattern, tool)) == accepted
            assert bool(hook.redact(question(name, tool=tool))) == accepted
        for invalid in (None, "", "a"*257, 1):
            assert hook.redact(question(name, invalid)) is None
        assert hook.redact(dict(question(name), agent_id="child")) is None


@pytest.mark.parametrize("verify", [False, True])
def test_private_questions_can_overlap_and_resume(tmp_path, monkeypatch, capsys, verify):
    monkeypatch.chdir(tmp_path)
    path = Path("m/events.sock")
    tasks, trace, registrations = Tasks("hooks"), Trace(), []
    with inbox.listen(path, verify=verify) as sock:
        def send(name, call="private-call", **kw):
            hook.forward(json.dumps(question(name, call, **kw)), path)
            event = inbox.receive(sock, lambda *pair: registrations.append(pair))
            assert "private" not in str(vars(event))
            task = live.apply(tasks, tasks.now + 1_200, event)
            trace.record(tasks, event, task)
            assert "private" not in json.dumps(live.snapshot(task, "cat", 60))
            return task

        assert send("PreToolUse").state == "unknown"
        assert send("UserPromptSubmit").state == "running"
        assert send("UserPromptSubmit", turn="second").active == 2
        assert send("PreToolUse", turn="second").id == "T2"
        assert send("PreToolUse", "other", tool="request_user_input_async").waiting == 2
        assert send("PreToolUse").waiting == 2
        assert send("PostToolUse", turn="second").id == "T1"
        assert send("PostToolUse").state == "waiting"
        assert send("PostToolUse").state == "waiting"
        assert send("PreToolUse").state == "waiting"
        assert send("PreModelRequest").state == "waiting"
        assert send("PostToolUse", "other", tool="request_user_input_async").state == "running"
        assert send("PostToolUse", "early").state == "running"
        assert send("PreToolUse", "early").state == "running"
        assert send("PreToolUse", "last").state == "waiting"
        assert send("Interrupt").waiting == 0
        assert send("PostToolUse", "last").active == 1
        assert send("Stop", turn="second").state != "completed"
        assert len(registrations) == (2 if verify else 0)
    output = capsys.readouterr().out
    assert "PreToolUse" in output and "PostToolUse" in output
    assert "private" not in output and hashlib.sha256(b"private-call").hexdigest() not in output


def test_question_and_verified_wait_are_independent():
    tasks = Tasks("hooks")
    def send(kind, request=""):
        return live.apply(tasks, tasks.now + 1_000, Event(kind, "a", request, source="hooks"))

    send("start")
    send("wait", "waitingOnApproval")
    send("question", "input")
    assert send("question_end", "input").state == "waiting"
    assert send("resolve", "waitingOnApproval").state == "running"
    assert send("question", "new").state == "waiting"
    assert send("failed").waiting == 0
    assert send("question_end", "new").state == "failed"


@pytest.mark.parametrize("key", [[], ["raw"], [None], ["a"*65], ["A"*64]])
def test_malformed_question_never_registers(key):
    data = ["question", "a"*64, "b"*64, *key]
    sock = SimpleNamespace(recv=lambda _: json.dumps(data).encode())
    assert inbox.receive(sock, pytest.fail) is None


@pytest.mark.parametrize("kind,state", [("Stop", "unknown"), ("stopped", "stopped"),
                                         ("completed", "completed"), ("failed", "failed"),
                                         ("lost", "unknown")])
def test_early_return_keeps_question_visible_until_evidence(kind, state):
    tasks = Tasks("hooks")

    def send(ms, name, req=""):
        event = Event(name, "q", req, source="hooks", event_id=name + ":" + req if req else "")
        return live.apply(tasks, ms, event)

    send(0, "start")
    send(100, "question", "one")
    assert send(152, "question_end", "one").state == "waiting"
    assert send(845, "attempt").state == "waiting"
    assert send(10_000, "question_end", "one").state == "waiting"
    assert tasks.update(20_000).waiting == 1
    result = send(20_001, kind)
    assert result.state == state and result.waiting == 0


def test_verified_input_resolution_does_not_clear_permission():
    tasks = Tasks("hooks")

    def send(kind, req=""):
        return live.apply(tasks, tasks.now + 1, Event(kind, "q", req, source="hooks"))

    send("start")
    send("question", "one")
    send("question_end", "one")
    send("wait", "waitingOnApproval")
    send("wait", "waitingOnUserInput")
    assert send("resolve", "waitingOnUserInput").state == "waiting"
    assert send("resolve", "waitingOnApproval").state == "running"


def test_desktop_reply_resumes_only_its_turn_without_resetting_elapsed():
    tasks = Tasks("hooks")

    def send(ms, kind, turn="a", req=""):
        return live.apply(tasks, ms, Event(kind, turn, req, source="hooks"))

    send(0, "start")
    send(100, "question", req="one")
    send(128, "question_end", req="one")
    assert send(140, "attempt").waiting == 1
    send(300, "start", "b")
    send(400, "question", "b", "second")
    send(443, "question_end", "b", "second")
    assert send(12_000, "attempt").waiting == 2
    result = send(12_500, "start", "b")
    assert result.id == "T1" and result.waiting == 1
    assert send(13_000, "attempt").waiting == 1
    result = send(15_000, "start")
    assert result.state == "running" and result.waiting == 0 and result.elapsed_s == 15


def test_same_turn_input_preserves_other_questions_and_permissions():
    tasks = Tasks("hooks")

    def send(kind, req=""):
        return live.apply(tasks, tasks.now + 50, Event(kind, "a", req, source="hooks"))

    send("start")
    send("wait", "waitingOnApproval")
    for req in ("one", "two"):
        send("question", req)
        send("question_end", req)
    assert send("start").state == "waiting"
    assert send("start").state == "waiting"
    assert send("resolve", "waitingOnApproval").state == "running"
