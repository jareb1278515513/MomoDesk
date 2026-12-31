"""AppKit 集成测试只用内存视图，绝不注册登录项、访问 Hook 或连接设备。"""
from dataclasses import replace
from queue import SimpleQueue
from types import SimpleNamespace

import pytest

kit = pytest.importorskip("AppKit")
from momodesk import menu
from momodesk.preferences import Preferences
from momodesk.runtime import View
from momodesk.state import Task, TaskRow


def find(root, command):
    for item in root.itemArray():
        if item.representedObject() == command:
            return item
        if item.submenu() and (found := find(item.submenu(), command)):
            return found


@pytest.fixture
def tray(monkeypatch):
    monkeypatch.setattr(menu, "login_status", lambda: "unavailable")
    app = kit.NSApplication.sharedApplication()
    app.setActivationPolicy_(kit.NSApplicationActivationPolicyAccessory)
    runtime = SimpleNamespace(prefs=Preferences(), commands=SimpleQueue(), view=View())
    delegate = menu.MenuDelegate.alloc().init()
    writes = []
    delegate.setup(runtime, writes.append)
    try:
        delegate.menuNeedsUpdate_(delegate.menu)
        yield delegate, writes
    finally:
        delegate.release_ui()


def test_menu_preferences_and_brightness(tray):
    d, writes = tray
    assert d.status.button().image() and d.menu.numberOfItems() >= 10
    for key in ("page:performance", "pet:neon", "toggle:light", "interval:5", "hold:30"):
        item = find(d.menu, key)
        assert item.isEnabled()
        d.choose_(item)
    assert d.prefs == Preferences(page="performance", pet="neon", light=False, interval=5, hold=30)
    assert not find(d.menu, "page:unread") and not find(d.menu, "login:")
    for level in (20, 40, 68):
        d.slider.setIntegerValue_(level)
        d.slide_(d.slider)
    assert len(writes) == 5
    d.menuDidClose_(d.menu)
    assert len(writes) == 6 and writes[-1].brightness == 68
    assert d.brightness_value.stringValue() == "68%"


def test_menu_reminders_are_not_approval_actions(tray):
    d, writes = tray
    d.runtime.view = View(
        task=Task("waiting", "T2", 3, 1, completed=4),
        rows=(TaskRow("T2", "test", "waiting", 12), TaskRow("T3", None, "failed", 90)),
        metrics=dict(cpu=0, ram=82, battery=None, ram_used_mib=13435, ram_total_mib=16384),
        connection="已连接")
    d.refresh_(None)
    d.menuNeedsUpdate_(d.menu)
    assert d.header.counts[0].stringValue() == "运行  2"
    assert d.header.counts[1].stringValue() == "等待  1"
    assert d.header.counts[2].stringValue() == "完成  4"
    assert "13.1 / 16" in d.header.detail.stringValue()
    assert d.header.bars[2].isHidden() and not d.header.bars[0].isHidden()
    assert "?" in d.status.button().title()
    assert not find(d.menu, "dismiss:T2")
    d.choose_(find(d.menu, "dismiss:T3"))
    assert d.runtime.commands.get_nowait() == ("dismiss", "T3")
    assert not writes
    d.runtime.view = replace(d.runtime.view, task=Task("running", "T2", 1))
    d.refresh_(None)
    assert not d.status.button().title()


def test_badges_opt_in_and_save_failure(tray):
    d, writes = tray
    d.choose_(find(d.menu, "toggle:badges"))
    d.menuNeedsUpdate_(d.menu)
    d.choose_(find(d.menu, "page:unread"))
    d.choose_(find(d.menu, "toggle:badges"))
    assert not d.prefs.badges and d.prefs.page == "auto"
    def fail(_):
        raise OSError
    d.save = fail
    d.choose_(find(d.menu, "pet:neon"))
    assert d.prefs.pet == "cat" and "失败" in d.error
