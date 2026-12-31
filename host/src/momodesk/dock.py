"""只读运行中目标应用的 Dock 数字角标。子进程只向父进程返回白名单字段。"""
import json
import re
import subprocess
import sys
import time

from .protocol import MAX_VALUE

TARGETS = {"wechat": ("微信", "com.tencent.xinWeChat"),
           "mail": ("邮件", "com.apple.mail"),
           "messages": ("信息", "com.apple.MobileSMS")}
REASONS = {"denied": "未授权辅助功能", "closed": "未运行", "missing": "未找到图标",
           "blank": "无数字", "error": "不可用", "disabled": "未开启"}


def numeric(label):
    if isinstance(label, str) and re.fullmatch(r"[0-9]{1,10}", label.strip()):
        value = int(label)
        if value <= MAX_VALUE:
            return value
    return "blank"


def read_items(paths, items, attribute):
    """按运行应用的 URL 精确匹配，其他图标只检查角色与 URL。"""
    result = {name: "missing" if path else "closed" for name, path in paths.items()}
    for item in items:
        try:
            if attribute(item, "AXSubrole") != "AXApplicationDockItem":
                continue
            url = attribute(item, "AXURL")
            if not url:
                continue
            path = str(url.path())
        except Exception:
            continue
        for name, target in paths.items():
            if target and path == target:
                try:
                    result[name] = numeric(attribute(item, "AXStatusLabel"))
                except Exception:
                    result[name] = "error"
    return result


def probe():
    import ApplicationServices as ax
    from AppKit import NSRunningApplication

    if not ax.AXIsProcessTrusted():
        return dict.fromkeys(TARGETS, "denied")
    running = NSRunningApplication.runningApplicationsWithBundleIdentifier_
    dock = running("com.apple.dock")
    if len(dock) != 1:
        return dict.fromkeys(TARGETS, "error")
    root = ax.AXUIElementCreateApplication(dock[0].processIdentifier())
    ax.AXUIElementSetMessagingTimeout(root, 0.4)

    def attr(item, key):
        code, value = ax.AXUIElementCopyAttributeValue(item, key, None)
        if code == 0:
            return value
        if code != ax.kAXErrorNoValue:
            raise OSError

    paths = {}
    for name, (_, bundle) in TARGETS.items():
        try:
            matches = running(bundle)
            paths[name] = str(matches[0].bundleURL().path()) if matches else None
        except Exception:
            continue
    items = []
    for group in attr(root, "AXChildren") or []:
        if attr(group, "AXRole") == "AXList":
            items.extend(attr(group, "AXChildren") or [])
    return read_items(paths, items, attr)


def scan():
    try:
        # 打包后的可执行文件是菜单栏入口，不能将它当作 python -m 调用。
        args = ["--dock-probe"] if getattr(sys, "frozen", False) else ["-I", "-m", "momodesk.dock"]
        raw = subprocess.run([sys.executable, *args],
                             capture_output=True, timeout=7, check=True).stdout
        values = json.loads(raw)
        if not isinstance(values, dict):
            raise ValueError
    except (ValueError, OSError, subprocess.SubprocessError):
        values = {}
    result = {}
    for name in TARGETS:
        v = values.get(name)
        valid = (type(v) is int and 0 <= v <= MAX_VALUE) or (isinstance(v, str) and v in REASONS)
        result[name] = v if valid else "error"
    return result


def describe(values):
    return "  ".join(f"{label} {REASONS.get(values[name], values[name])}"
                     for name, (label, _) in TARGETS.items())


def watch(seconds):
    previous = {}
    start = time.monotonic()
    while True:
        tick = time.monotonic()
        values = scan()
        print("Dock 角标  " + describe(values), flush=True)
        for name, value in values.items():
            if type(value) is int:
                if name in previous and previous[name] != value:
                    print(f"{TARGETS[name][0]} 已检测到两次不同的数字，请与 Dock 核对", flush=True)
                previous[name] = value
        if tick - start + 10 > seconds or all(v == "denied" for v in values.values()):
            return 0
        time.sleep(max(0, tick + 10 - time.monotonic()))


if __name__ == "__main__":
    try:
        print(json.dumps(probe()))
    except Exception:
        print("{}")
