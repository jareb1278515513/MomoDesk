from dataclasses import replace

import pytest

from momodesk.demo import Demo
from momodesk.device import VirtualDevice
from momodesk.protocol import InvalidFrame, decode, encode
from momodesk.state import Event, Tasks
from momodesk.transport import MemorySerial


def test_long_batch_and_waiting_priority():
    tasks = Tasks()
    for key in "abcde":
        tasks.update(0, Event("start", key))
    tasks.update(1, Event("wait", "b", "question"))
    tasks.update(2, Event("wait", "c", "approval"))
    for i, key in enumerate("ade", 1):
        now = i * 600_000
        task = tasks.update(now, Event("completed", key))
        assert (task.id, task.state, task.active, task.waiting, task.completed) == (
            "T2", "waiting", 5-i, 2, i)
        assert task.notice is None and tasks.notices == 0
        assert tasks.update(now, Event("completed", key)) == task
    assert [r.id for r in tasks.completed_rows()] == ["T5", "T4", "T1"]
    assert tasks.update(2_000_000, Event("start", "f")).completed == 3
    assert tasks.update(2_000_100, Event("resolve", "b", "question")).id == "T3"
    assert tasks.update(2_000_200, Event("completed", "b")).completed == 4
    assert tasks.update(2_000_300, Event("resolve", "c", "approval")).state == "running"
    assert tasks.update(2_000_400, Event("completed", "f")).completed == 5
    final = tasks.update(2_000_500, Event("completed", "c"))
    assert final.state == "completed" and final.completed == 6 and final.notice == "N1"
    assert tasks.update(2_120_499) == final
    assert tasks.update(2_120_500).completed == 0 and not tasks.completed_rows()
    assert tasks.notices == 1


def test_stop_gap_delay_and_restart_do_not_cross_batches():
    tasks = Tasks("hooks", verify=True)
    a = Event("start", "a", session="first", source="hooks")
    b = replace(a, session="second")
    for event in (a, b):
        tasks.update(0, event)
        tasks.update(0, replace(event, kind="check_pending"))
    assert tasks.update(1, replace(a, kind="completed")).completed == 1
    task = tasks.update(2000, replace(b, kind="Stop"))
    assert task.state == "unknown" and task.completed == 1 and task.active == 0
    final = tasks.update(3000, replace(b, kind="completed", age_ms=1000))
    assert final.completed == 2 and tasks.next_expiry() == 122000
    c = replace(a, turn="next")
    assert tasks.update(4000, c) == final
    assert tasks.update(4010, replace(c, kind="check_unavailable")) == final
    assert tasks.update(4100, replace(c, kind="check_pending")).completed == 0
    assert tasks.recent_completion() is None and tasks.completed_rows() == []
    assert tasks.update(4200, replace(a, kind="completed")).completed == 0
    assert tasks.update(4300, replace(c, kind="completed")).completed == 1
    assert Tasks("hooks").update(0).completed == 0


def test_filtered_and_fast_confirmed_turns():
    tasks = Tasks("hooks", verify=True)
    a = Event("start", "a", source="hooks")
    for key in "ab":
        tasks.update(0, replace(a, turn=key))
    tasks.update(1, replace(a, kind="excluded"))
    assert tasks.update(2, replace(a, kind="completed")).completed == 0
    assert tasks.update(3, replace(a, kind="completed", turn="b")).completed == 1
    assert tasks.update(4, replace(a, kind="failed", turn="b")).completed == 0


def test_old_unknown_late_result_excluded_and_failure_preserved():
    tasks = Tasks("hooks")
    def send(kind, turn):
        return tasks.update(tasks.now + 10, Event(kind, turn, source="hooks"))
    send("start", "a")
    send("start", "b")
    send("completed", "a")
    send("Stop", "b")
    assert send("start", "c").completed == 0
    assert send("completed", "b").completed == 0
    send("start", "d")
    send("start", "e")
    send("failed", "d")
    assert send("completed", "c").state == "failed"
    assert send("seen", "d").completed == 1
    assert send("stopped", "e").completed == 1
    assert tasks.update(tasks.now + 3000).completed == 0


def test_manual_clear_child_and_other_sources_never_add_successes():
    tasks = Tasks()
    tasks.update(0, Event("start", "a"))
    tasks.update(1, Event("start", "b"))
    tasks.dismiss("T1")
    for event in (Event("completed", "a"), Event("completed", "child", child=True),
                  Event("completed", "other", source="hooks"), Event("tool_error", "b")):
        assert tasks.update(2, event).completed == 0
    assert tasks.update(3, Event("completed", "b")).completed == 1


def test_virtual_reconnect_and_switch_keep_batch_without_replaying():
    device = VirtualDevice()
    demo = Demo("cat", MemorySerial(device))
    for i, event in enumerate([Event("start", "a"), Event("start", "b"),
                               Event("wait", "b", "q"), Event("disconnect"),
                               Event("completed", "a"), Event("switch"), Event("reconnect")]):
        demo.step(i, event)
    assert device.frame["task"]["completed"] == 1 and device.frame["pet"] == "neon"
    assert device.state == "waiting" and device.plays == 0
    demo.step(100, Event("completed", "b"))
    assert device.frame["task"]["completed"] == 2 and device.plays == 1


@pytest.mark.parametrize("value", [None, True, -1, 65536, 1.0, "2", {}])
def test_optional_wire_count_is_strict(samples, value):
    sample = samples[0]
    assert "completed" not in decode(encode(sample))["task"]
    sample["task"]["completed"] = 65535
    assert decode(encode(sample))["task"]["completed"] == 65535
    sample["task"]["completed"] = value
    with pytest.raises(InvalidFrame):
        encode(sample)


def test_mac_history_after_two_minutes_and_small_terminal(monkeypatch, capsys):
    from momodesk.dashboard import Dashboard
    import os

    panel, tasks = Dashboard(), Tasks()
    panel.tty = True
    for name in "abcdef":
        tasks.update(0, Event("start", name, project="Work"))
    tasks.update(10, Event("wait", "b", "approval"))
    for index, key in enumerate("acde"):
        tasks.update(20+index, Event("completed", key))
    task = tasks.update(180000)
    monkeypatch.setattr("shutil.get_terminal_size", lambda: os.terminal_size((80, 24)))
    panel.update(tasks, task, "仅 Mac")
    out = capsys.readouterr().out
    assert "运行 1" in out and "等待 1" in out and "完成 4" in out
    assert "本批已完成" in out and "最近完成" not in out
    assert out.index("› T2") < out.index("本批已完成") < out.index("T5") < out.index("T1")
    monkeypatch.setattr("shutil.get_terminal_size", lambda: os.terminal_size((80, 9)))
    panel.update(tasks, task, "仅 Mac")
    out = capsys.readouterr().out
    assert "› T2" in out and "等待确认" in out and "完成 4" in out and "本批已完成" not in out
