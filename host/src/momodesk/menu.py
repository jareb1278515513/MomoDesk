"""macOS 菜单栏。AppKit 只在主线程执行，串口和核验由 Runtime 持有。"""
from dataclasses import replace
from pathlib import Path
import sys
import time

import AppKit as kit
import objc
from Foundation import NSObject, NSRunLoop, NSRunLoopCommonModes, NSTimer

from . import preferences, usb
from .dashboard import LABELS, duration
from .lifecycle import Lifecycle
from .monitor import POWER
from .preferences import HOLDS, INTERVALS, MODES
from .runtime import Runtime

PETS = {"cat": "像素橘猫", "neon": "电子表情"}
PAGES = {"codex": "Codex", "performance": "Mac 性能", "unread": "应用角标"}
WIDTH = 310


def label(parent, frame, size=12, color=None, *, bold=False):
    field = kit.NSTextField.labelWithString_("")
    field.setFrame_(frame)
    field.setFont_((kit.NSFont.boldSystemFontOfSize_ if bold else kit.NSFont.systemFontOfSize_)(size))
    field.setTextColor_(color or kit.NSColor.labelColor())
    field.setLineBreakMode_(kit.NSLineBreakByTruncatingTail)
    parent.addSubview_(field)
    return field


def separator(menu):
    menu.addItem_(kit.NSMenuItem.separatorItem())


def menu_for(title):
    menu = kit.NSMenu.alloc().initWithTitle_(title)
    menu.setAutoenablesItems_(False)
    return menu


def seconds(n):
    return f"{n//60} 分钟" if n % 60 == 0 else f"{n} 秒"


def login_status():
    if not getattr(sys, "frozen", False):
        return "unavailable"
    try:
        import ServiceManagement as sm
        status = sm.SMAppService.mainAppService().status()
        if status == sm.SMAppServiceStatusEnabled:
            return "enabled"
        if status == sm.SMAppServiceStatusRequiresApproval:
            return "pending"
        return "disabled"
    except (ImportError, AttributeError, objc.error):
        return "unavailable"


def toggle_login():
    import ServiceManagement as sm
    service = sm.SMAppService.mainAppService()
    if login_status() in ("enabled", "pending"):
        ok, _ = service.unregisterAndReturnError_(None)
    else:
        ok, _ = service.registerAndReturnError_(None)
    if not ok:
        raise OSError


class Header:
    def __init__(self, image):
        self.view = kit.NSView.alloc().initWithFrame_(((0, 0), (WIDTH, 145)))
        icon = kit.NSImageView.alloc().initWithFrame_(((16, 104), (40, 32)))
        icon.setImage_(image)
        icon.setImageScaling_(kit.NSImageScaleProportionallyUpOrDown)
        self.view.addSubview_(icon)
        self.title = label(self.view, ((66, 118), (225, 20)), 15, bold=True)
        self.connection = label(self.view, ((66, 100), (232, 17)), 11, kit.NSColor.secondaryLabelColor())
        self.counts, self.metrics, self.bars = [], [], []
        for i, (name, color) in enumerate(zip(("CPU", "内存", "电量"), (
                kit.NSColor.systemGreenColor(), kit.NSColor.systemPurpleColor(), kit.NSColor.systemBlueColor()))):
            x = 16 + i*96
            self.counts.append(label(self.view, ((x, 72), (90, 19)), 13, bold=True))
            self.metrics.append(label(self.view, ((x, 47), (88, 17)), 12))
            bar = kit.NSLevelIndicator.alloc().initWithFrame_(((x, 35), (84, 7)))
            bar.setLevelIndicatorStyle_(kit.NSLevelIndicatorStyleContinuousCapacity)
            bar.setMinValue_(0)
            bar.setMaxValue_(100)
            bar.setWarningValue_(101)
            bar.setCriticalValue_(102)
            bar.setFillColor_(color)
            bar.setEditable_(False)
            bar.setAccessibilityLabel_(name)
            self.view.addSubview_(bar)
            self.bars.append(bar)
        self.detail = label(self.view, ((16, 8), (281, 18)), 11, kit.NSColor.secondaryLabelColor())

    def update(self, view):
        task = view.task
        self.title.setStringValue_(f"MomoDesk    {LABELS[task.state]}")
        self.connection.setStringValue_(f"{view.connection}  ·  {PAGES[view.page]}")
        linked = kit.NSColor.systemGreenColor().blendedColorWithFraction_ofColor_(.35, kit.NSColor.labelColor())
        self.connection.setTextColor_(linked if view.connection == "已连接" else kit.NSColor.secondaryLabelColor())
        for item, name, value in zip(self.counts, ("运行", "等待", "完成"),
                                     (task.active-task.waiting, task.waiting, task.completed)):
            item.setStringValue_(f"{name}  {value}")
        m = view.metrics
        for item, bar, name, key in zip(self.metrics, self.bars, ("CPU", "内存", "电量"),
                                        ("cpu", "ram", "battery")):
            value = m.get(key)
            item.setStringValue_(f"{name}  {value}%" if value is not None else f"{name}  —")
            bar.setDoubleValue_(value or 0)
            bar.setHidden_(value is None)
        info = []
        if m.get("ram_total_mib"):
            info.append(f'内存 {m["ram_used_mib"]/1024:.1f} / {m["ram_total_mib"]/1024:g} GiB')
        if m.get("power"):
            info.append(POWER[m["power"]])
        self.detail.setStringValue_("   ·   ".join(info) or "等待系统采样")


class MenuDelegate(NSObject):
    @objc.python_method
    def setup(self, runtime, save=preferences.save):
        self.runtime, self.prefs, self.save = runtime, runtime.prefs, save
        self.error = ""
        self.status = kit.NSStatusBar.systemStatusBar().statusItemWithLength_(kit.NSVariableStatusItemLength)
        image = kit.NSImage.alloc().initWithContentsOfFile_(str(Path(__file__).with_name("cat.png")))
        if not image:
            raise OSError("缺少菜单栏图标")
        self.header = Header(image)
        small = image.copy()
        small.setSize_((20, 16))
        button = self.status.button()
        button.setImage_(small)
        button.setImagePosition_(kit.NSImageLeading)
        button.setAccessibilityLabel_("MomoDesk 默默桌宠")
        self.menu = menu_for("MomoDesk")
        self.menu.setDelegate_(self)
        self.status.setMenu_(self.menu)
        self.lifecycle = Lifecycle.alloc().init()
        self.lifecycle.attach_(runtime)
        self.timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            .5, self, "refresh:", None, True)
        NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)
        self.refresh_(None)

    @objc.python_method
    def release_ui(self):
        self.finishSlider_(None)
        self.timer.invalidate()
        self.lifecycle.detach()
        self.menu.setDelegate_(None)
        kit.NSStatusBar.systemStatusBar().removeStatusItem_(self.status)

    def applicationWillTerminate_(self, notification):
        self.release_ui()
        self.runtime.close()

    def refresh_(self, timer):
        if timer and getattr(self, "diagnose", None) and self.diagnose(self.runtime, self.lifecycle):
            self.release_ui()
            self.runtime.close()
            app = kit.NSApplication.sharedApplication()
            app.stop_(self)
            # 定时器不产生 NSEvent。唤醒空闲的 AppKit 循环，使限时诊断按时退出。
            event = kit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                kit.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0)
            app.postEvent_atStart_(event, True)
            return
        view = self.runtime.view
        if view.updated and time.monotonic()-view.updated > 10:
            view = replace(view, connection="观察器无响应，请重新启动")
        self.header.update(view)
        button = self.status.button()
        task = view.task
        badge = f" ? {task.waiting}" if task.waiting else " !" if task.state == "failed" else ""
        button.setTitle_(badge)
        button.setToolTip_(f"MomoDesk · {view.connection} · {LABELS[task.state]}\n{view.summary}")

    @objc.python_method
    def item(self, menu, title, action=None, *, symbol=None, checked=False, child=None, key=""):
        item = kit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, "choose:" if action else None, key)
        if action:
            item.setTarget_(self)
            item.setRepresentedObject_(action)
        if child is not None:
            item.setSubmenu_(child)
        item.setEnabled_(action is not None or child is not None)
        if checked:
            item.setState_(kit.NSControlStateValueOn)
        if symbol:
            image = kit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, None)
            if image:
                item.setImage_(image)
        menu.addItem_(item)
        return item

    @objc.python_method
    def choices(self, parent, title, key, mapping, symbol):
        submenu = menu_for(title)
        current = getattr(self.prefs, key)
        for value, name in mapping.items():
            self.item(submenu, name, f"{key}:{value}", checked=current == value)
        self.item(parent, f"{title}    {mapping[current]}", child=submenu, symbol=symbol)

    @objc.python_method
    def brightness(self):
        row = kit.NSView.alloc().initWithFrame_(((0, 0), (WIDTH, 34)))
        label(row, ((16, 8), (68, 19)), 13).setStringValue_("屏幕亮度")
        self.brightness_value = label(row, ((251, 8), (52, 19)), 12)
        self.brightness_value.setStringValue_(f"{self.prefs.brightness}%")
        slider = kit.NSSlider.alloc().initWithFrame_(((84, 6), (160, 23)))
        slider.setMinValue_(10)
        slider.setMaxValue_(100)
        slider.setIntegerValue_(self.prefs.brightness)
        slider.setContinuous_(True)
        slider.setTarget_(self)
        slider.setAction_("slide:")
        slider.setAccessibilityLabel_("屏幕亮度")
        row.addSubview_(slider)
        self.slider = slider
        item = self.item(self.menu, "")
        item.setEnabled_(True)
        item.setView_(row)

    def slide_(self, sender):
        level = int(sender.integerValue())
        self.brightness_value.setStringValue_(f"{level}%")
        self.runtime.commands.put(("prefs", replace(self.prefs, brightness=level)))
        if getattr(self, "pending", None):
            self.pending.invalidate()
        self.pending = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            .25, self, "finishSlider:", None, False)

    def finishSlider_(self, timer):
        if getattr(self, "pending", None):
            self.pending.invalidate()
            self.pending = None
            self.apply(replace(self.prefs, brightness=int(self.slider.integerValue())))

    def menuDidClose_(self, menu):
        self.finishSlider_(None)

    def menuNeedsUpdate_(self, menu):
        self.finishSlider_(None)
        menu.removeAllItems()
        prefs, view = self.prefs, self.runtime.view
        header = self.item(menu, "")
        header.setEnabled_(True)
        header.setView_(self.header.view)
        if self.error:
            self.item(menu, self.error)
        separator(menu)
        tasks = menu_for("任务列表")
        if not view.rows:
            self.item(tasks, "暂无可展示的任务")
        for row in view.rows:
            title = "    ".join(filter(None, (row.id, row.conversation, row.project, LABELS[row.state],
                                                duration(row.elapsed_s), row.detail)))
            self.item(tasks, title)
            if row.state == "failed":
                self.item(tasks, f"标记 {row.id} 异常已查看", f"dismiss:{row.id}", symbol="checkmark")
        self.item(menu, "任务列表", child=tasks, symbol="checklist")
        modes = {k: v for k, v in MODES.items() if k != "unread" or prefs.badges}
        self.choices(menu, "显示模式", "page", modes, "display")
        self.choices(menu, "桌宠形象", "pet", PETS, "pawprint")
        self.brightness()
        self.item(menu, "RGB 提醒灯", "toggle:light", checked=prefs.light, symbol="lightbulb")
        separator(menu)
        devices = menu_for("设备")
        if not view.devices:
            self.item(devices, "未发现可配对的串口")
        for path in view.devices:
            self.item(devices, path, "port:"+path, checked=view.paired == path)
        if prefs.port:
            self.item(devices, "解除配对", "port:")
        separator(devices)
        self.item(devices, f"匹配 {view.reports}    不符 {view.mismatches}    启动标记 {view.boots}")
        self.item(devices, "等待板端回报" if view.age is None else f"最近有效回报在 {view.age} 秒前")
        if view.light:
            self.item(devices, "板端灯光开关    " + ("开" if view.light[1] else "关"))
        self.item(devices, "重新连接", "reconnect:", symbol="arrow.clockwise")
        self.item(menu, "设备与连接", child=devices, symbol="cable.connector")
        settings = menu_for("设置")
        self.choices(settings, "完成提示", "hold", {n: seconds(n) for n in HOLDS}, "timer")
        self.choices(settings, "轮播间隔", "interval", {n: seconds(n) for n in INTERVALS}, "repeat")
        separator(settings)
        self.item(settings, "更改下列来源会重建当前任务列表")
        self.item(settings, "本机终态核验与接续", "toggle:verify", checked=prefs.verify)
        self.item(settings, "读取 Dock 数字角标", "toggle:badges", checked=prefs.badges)
        separator(settings)
        login = login_status()
        self.item(settings, "登录时打开" + ("（等待系统批准）" if login == "pending" else ""),
                  "login:" if login != "unavailable" else None, checked=login in ("enabled", "pending"))
        self.item(menu, "设置", child=settings, symbol="gearshape")
        separator(menu)
        self.item(menu, "退出 MomoDesk", "quit:", key="q")

    @objc.python_method
    def apply(self, prefs):
        try:
            if self.prefs != prefs:
                self.save(prefs)
                self.prefs = prefs
            self.error = ""
        except OSError:
            self.error = "保存失败，已保留原设置"
        self.runtime.commands.put(("prefs", self.prefs))

    def choose_(self, sender):
        self.finishSlider_(None)
        key, value = sender.representedObject().split(":", 1)
        self.error = ""
        p = self.prefs
        try:
            if key == "quit":
                kit.NSApplication.sharedApplication().terminate_(self)
            elif key == "login":
                toggle_login()
            elif key == "port":
                self.apply(p.choose(value, usb.candidates()))
            elif key in ("dismiss", "reconnect"):
                self.runtime.commands.put((key, value))
            elif key == "toggle" and value in ("verify", "badges", "light"):
                if value == "badges" and p.badges and p.page == "unread":
                    p = replace(p, page="auto")
                self.apply(replace(p, **{value: not getattr(p, value)}))
            elif key in ("interval", "hold", "pet", "page"):
                self.apply(replace(p, **{key: int(value) if key in ("interval", "hold") else value}))
        except (ValueError, OSError, AttributeError, objc.error):
            self.error = "设置失败，请检查设备或系统登录项"


def run(diagnose=None):
    app = kit.NSApplication.sharedApplication()
    app.setActivationPolicy_(kit.NSApplicationActivationPolicyAccessory)
    delegate = MenuDelegate.alloc().init()
    app.setDelegate_(delegate)
    runtime = Runtime(preferences.load())
    delegate.setup(runtime)
    delegate.diagnose = diagnose
    runtime.start()
    app.run()
    return 0
