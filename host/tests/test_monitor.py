import json
from types import SimpleNamespace
from threading import Event
import subprocess

import pytest

from momodesk import dock, monitor
from momodesk.cli import main


@pytest.mark.parametrize("label,value", [
    ("0", 0), (" 123 ", 123), ("99+", "blank"), ("•", "blank"), ("", "blank"),
    (None, "blank"), ("１２", "blank"), ("-1", "blank"), ("2147483648", "blank"),
    ("2 private", "blank"), ("9"*500, "blank")])
def test_badge_number(label, value):
    assert dock.numeric(label) == value


def test_match_only_running_targets_and_fail_independently():
    seen = []
    def get(item, key):
        if key == "AXSubrole":
            return "AXApplicationDockItem"
        if key == "AXURL":
            return SimpleNamespace(path=lambda: item)
        assert key == "AXStatusLabel"
        seen.append(item)
        if item == "a":
            raise OSError
        return "103"
    assert dock.read_items(dict(wechat="a", mail="b", messages=None),
                           ["other", "a", "b"], get) == dict(wechat="error", mail=103, messages="closed")
    assert seen == ["a", "b"]


def test_scan_whitelist_timeout_and_manual_check(monkeypatch, capsys):
    data = {"wechat": True, "mail": 0, "messages": "private", "extra": "other"}
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=json.dumps(data)))
    assert dock.scan() == dict(wechat="error", mail=0, messages="error")
    def timeout(*a, **kw):
        raise subprocess.TimeoutExpired("dummy", 7)
    monkeypatch.setattr(subprocess, "run", timeout)
    assert set(dock.scan().values()) == {"error"}
    nums = iter([5, "blank", 3])
    monkeypatch.setattr(dock, "scan", lambda: dict(wechat=next(nums), mail="closed", messages="blank"))
    monkeypatch.setattr(dock, "time", SimpleNamespace(sleep=lambda _: None, monotonic=iter([0, 0, 1, 10, 11, 20]).__next__))
    assert main(["badges", "--seconds", "20"]) == 0
    assert "微信 已检测到" in capsys.readouterr().out


@pytest.mark.parametrize("plug,text,expected", [
    (True, "charging", "charging"), (True, "charged", "ac"), (True, "not charging", "ac"),
    (True, "discharging", "ac"), (False, "", "battery"), (None, "", None)])
def test_external_power_is_not_always_charging(monkeypatch, plug, text, expected):
    monkeypatch.setattr(monitor, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(monitor.psutil, "sensors_battery", lambda: SimpleNamespace(
        percent=71.8, power_plugged=plug))
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: f" -InternalBattery-0 72%; {text};")
    assert monitor.battery() == (72, expected)
    def fail(*a, **kw):
        raise OSError
    monkeypatch.setattr(subprocess, "check_output", fail)
    assert monitor.battery() == (72, "ac" if plug else expected)


def test_warmup_expiry_no_battery_and_denial(monkeypatch):
    now = 0
    monkeypatch.setattr(monitor, "time", SimpleNamespace(time=lambda: now))
    monkeypatch.setattr(monitor.psutil, "cpu_percent", lambda interval: 0 if not now else 37.7)
    monkeypatch.setattr(monitor.psutil, "virtual_memory", lambda: SimpleNamespace(percent=0, total=2**34, available=2**34))
    monkeypatch.setattr(monitor.psutil, "sensors_battery", lambda: None)
    monkeypatch.setattr(dock, "scan", lambda: dict.fromkeys(dock.TARGETS, "denied"))
    m = monitor.Monitor(badges=True)
    assert [p for p, _ in m.sources.values()] == [2, 2, 30, 10]
    for key, args in m.sources.items():
        m.sample(key, *args)
    assert m.read().metrics == dict(cpu=None, ram=0, battery=None, power=None,
                                    ram_used_mib=0, ram_total_mib=16384)
    assert set(m.read().apps.values()) == {None}
    assert "未授权" in m.read().summary()
    now = 2
    m.sample("cpu", *m.sources["cpu"])
    m.sample("dock", 10, lambda: dict(wechat=0, mail="blank", messages=109))
    m.sample("battery", 30, lambda: (80, "ac"))
    assert m.read().apps == dict(wechat=0, mail=None, messages=109)
    assert m.read().metrics["cpu"] == 38
    assert m.read().metrics["cpu_history"] == [None, 38]
    m.sample("ram", 2, lambda: 1 / 0)
    assert m.read().metrics["ram"] is None
    now = 6
    assert m.read().metrics["cpu"] is None and m.read().apps["wechat"] == 0
    now = 22
    assert m.read().apps["wechat"] is None and m.read().metrics["battery"] == 80
    now = 62
    m.sample("cpu", *m.sources["cpu"])
    assert set(m.read().metrics.values()) == {None}


def test_blocked_fetch_never_holds_cache_lock():
    slow, fast, release, stop = Event(), Event(), Event(), Event()
    m = monitor.Monitor(metrics=False, badges=True)
    def block():
        slow.set()
        release.wait(3)
    m.sources = {"dock": (10, block), "cpu": (2, lambda: fast.set())}
    try:
        m.start(stop)
        assert slow.wait(1) and fast.wait(1)
        assert m.read().metrics["cpu"] is None and not release.is_set()
    finally:
        stop.set()
        release.set()


def test_trend_and_ram_consistency(monkeypatch):
    m = monitor.Monitor()
    now = 0
    monkeypatch.setattr(monitor, "time", SimpleNamespace(time=lambda: now))
    for i in range(32):
        now += 2
        m.sample("cpu", 2, lambda: i)
    monkeypatch.setattr(monitor.psutil, "virtual_memory", lambda: SimpleNamespace(
        total=16*2**30, available=4*2**30, used=7*2**30, percent=75))
    m.sample("ram", 2, monitor.memory)
    reading = m.read()
    assert reading.metrics["cpu_history"] == list(range(2, 32))
    assert "12.0/16 GiB" in reading.summary()
    now += 4
    assert "cpu_history" not in m.read().metrics and "ram_total_mib" not in m.read().metrics


def test_frozen_badges_do_not_start_another_menu(monkeypatch):
    args = []
    def fake_run(cmd, **kwargs):
        args.append(cmd)
        return SimpleNamespace(stdout=b'{"mail": 1}')
    monkeypatch.setattr(dock, "sys", SimpleNamespace(frozen=True, executable="MomoDesk"))
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert dock.scan()["mail"] == 1
    assert args == [["MomoDesk", "--dock-probe"]]
