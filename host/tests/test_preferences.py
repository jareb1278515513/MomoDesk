from dataclasses import replace
import json
import os

import pytest

from momodesk import preferences as prefs, usb
from momodesk.cli import main
from momodesk.live import Pages
from momodesk.monitor import Monitor
from momodesk.state import Event, Tasks

PORT = "/dev/cu.usbmodem1"
DEVICES = {PORT: (*usb.BRIDGE, "test-id")}


@pytest.mark.parametrize("invalid", [
    {"hold": True}, {"interval": 0}, {"pet": "other"}, {"page": "unread"},
    {"port": PORT}, {"brightness": 9}, {"verify": 1}, {"light": 0},
    {"brightness": 90.0}, {"other": "abc"}, [], {"page": {"test": 1}},
])
def test_fallback(tmp_path, invalid):
    path = tmp_path/"config"
    path.write_text(json.dumps(invalid))
    assert prefs.load(path) == prefs.Preferences()


def test_atomic_and_private(tmp_path, monkeypatch):
    path = tmp_path/"app"/"preferences.json"
    value = prefs.Preferences(verify=True, light=False).choose(PORT, DEVICES)
    prefs.save(value, path)
    assert path.stat().st_mode & 0o077 == 0 and prefs.load(path) == value
    def fail(*a):
        raise OSError
    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        prefs.save(replace(value, pet="neon"), path)
    assert list(path.parent.iterdir()) == [path] and prefs.load(path) == value


def test_identity_can_move_but_cannot_be_replaced():
    value = prefs.Preferences().choose(PORT, DEVICES)
    assert value.locate({PORT: (*usb.BRIDGE, "other")}) is None
    assert value.locate({PORT+"b": DEVICES[PORT]}) == PORT+"b"
    assert value.locate({**DEVICES, PORT+"b": DEVICES[PORT]}) is None
    assert value.choose("", {}).locate(DEVICES) is None
    with pytest.raises(ValueError):
        value.choose(PORT, {})


def test_cli_prefs(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(prefs, "PREFERENCES", tmp_path/"app"/"preferences.json")
    monkeypatch.setattr(usb, "candidates", lambda: DEVICES)
    assert main(["settings", "--port", PORT, "--pet", "neon", "--page", "performance",
                 "--no-light", "--verify", "--hold", "60", "--interval", "5"]) == 0
    assert "test-id" not in capsys.readouterr().out
    value = prefs.load()
    assert value.verify and not value.light and value.locate(DEVICES) == PORT
    assert main(["settings", "--brightness", "101"]) == 1 and prefs.load() == value
    assert main(["settings", "--port", "none"]) == 0 and not prefs.load().serial


def test_custom_hold_and_rotation_isolated():
    tasks, other = Tasks(), Tasks()
    tasks.hold["completed"] = 15_000
    for t in (tasks, other):
        t.update(0, Event("start", "a"))
        t.update(10, Event("completed", "a"))
    assert tasks.next_expiry() == 15010 and other.next_expiry() == 120010
    assert tasks.update(15009).state == "completed"
    idle = tasks.update(15010)
    assert idle.state == "idle" and other.update(15010).state == "completed"
    pages, monitor = Pages("auto", 5), Monitor(False)
    monitor.sample("cpu", 2, lambda: 10)
    assert pages.select(0, idle, monitor.read()) == "codex"
    assert pages.select(5, idle, monitor.read()) == "performance"
