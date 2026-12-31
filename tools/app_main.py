"""Finder 入口。普通启动走菜单，子进程和自检均不重复创建观察器。"""
import json
import os
import sys


def self_check():
    from queue import SimpleQueue
    from types import SimpleNamespace
    import AppKit as kit
    from momodesk.menu import MenuDelegate
    from momodesk.preferences import Preferences
    from momodesk.runtime import View
    from momodesk.state import Task

    app = kit.NSApplication.sharedApplication()
    app.setActivationPolicy_(kit.NSApplicationActivationPolicyAccessory)
    delegate = MenuDelegate.alloc().init()
    runtime = SimpleNamespace(prefs=Preferences(), commands=SimpleQueue(),
                              view=View(task=Task("waiting", "T1", 2, 1),
                                        metrics=dict(cpu=20, ram=30, battery=85)))
    writes = []
    delegate.setup(runtime, writes.append)
    try:
        delegate.menuNeedsUpdate_(delegate.menu)
        delegate.slider.setIntegerValue_(45)
        delegate.slide_(delegate.slider)
        delegate.menuDidClose_(delegate.menu)
        if (not delegate.status.button().image() or not delegate.status.button().title()
                or len(writes) != 1 or writes[0].brightness != 45):
            raise RuntimeError("菜单栏自检失败")
    finally:
        delegate.release_ui()


def main():
    if sys.argv[1:] == ["--dock-probe"]:
        from momodesk.dock import probe
        try:
            data = probe()
        except Exception:
            data = {}
        os.write(1, json.dumps(data).encode())
        return 0
    if len(sys.argv) == 3 and sys.argv[1] == "--diagnose":
        import soak
        return soak.run(int(sys.argv[2]))
    if sys.argv[1:] == ["--self-check"]:
        self_check()
        os.write(1, b"MomoDesk AppKit OK\n")
        return 0
    from momodesk.menu import run
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
