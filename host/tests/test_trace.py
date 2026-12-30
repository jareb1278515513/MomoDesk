from types import SimpleNamespace
import subprocess
import sys
from pathlib import Path

from momodesk.live import apply
from momodesk.state import Event, Tasks
from momodesk.trace import Trace


def test_trace_exec_redacts():
    cli = Path(sys.executable).with_name("momodesk")
    data = b'{"type":"turn.started","text":"private"}\n{"type":"turn.failed","error":"private"}\n'
    out = subprocess.check_output([cli, "trace", "--no-metrics", "--source", "exec"], input=data, timeout=3).decode()
    assert "private" not in out and "failed=1" in out and "T1 failed" in out


def test_event_and_front_are_distinct(capsys):
    tasks, trace = Tasks("hooks"), Trace()
    for i, (name, key) in enumerate([("start", "one"), ("start", "two"),
                                     ("permission", "two"), ("Stop", "one")]):
        event = Event(name, key, session="private", source="hooks")
        trace.record(tasks, event, apply(tasks, i, event))
    trace.summary()
    out = capsys.readouterr().out
    assert "T2 PermissionRequest · 主显示 T1 running" in out
    assert "T1 Stop · 主显示 T2 running" in out
    assert "private" not in out and "UserPromptSubmit=2" in out


def test_fragmented_reports_reconnect_and_mismatch(capsys):
    report = b"MOMO seq=1 state=0 pet=0 page=0 bl=60 plays=3 fps10=125 psram=8000000 missing=0\n"
    chunks = iter([b"private\n" + report[:18], report[18:], report.replace(b"state=0", b"state=1"),
                   b"x" * 512, report[:18], report[18:]])
    link = SimpleNamespace(port=SimpleNamespace(read=lambda _: next(chunks)),
                           session=SimpleNamespace(seq=1),
                           last=dict(task=dict(state="running"), pet="cat", brightness=60))
    trace = Trace()
    trace.board(link)
    link.session.seq = 2
    link.last["task"]["state"] = "unknown"
    trace.board(link)
    trace.board(link)
    trace.board(link)
    assert not trace.buffer
    trace.board(link)
    link.session = SimpleNamespace(seq=1)
    trace.board(link)
    assert trace.matches == trace.mismatches == 1
    assert "private" not in capsys.readouterr().out


def test_board_task_details_strict_counts_without_name(capsys):
    data = b"MOMO tasks seq=1 running=2 waiting=1 aliasLen=8\r\n"
    chunks = iter([data[:15], data[15:], data.replace(b"running=2", b"running=1"),
                   data.replace(b"Len=8", b"Len=6"), data.replace(b"seq=1", b"seq=2")])
    link = SimpleNamespace(port=SimpleNamespace(read=lambda _: next(chunks)),
                           session=SimpleNamespace(seq=1),
                           last=dict(task=dict(state="waiting", active=3, waiting=1, project="MyLifeOS"),
                                     pet="cat", brightness=60))
    trace = Trace()
    for _ in range(5):
        trace.board(link)
    assert trace.task_matches == 1 and trace.mismatches == 2
    out = capsys.readouterr().out
    assert "运行=2 等待=1" in out and "MyLifeOS" not in out
