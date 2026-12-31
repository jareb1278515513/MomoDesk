"""菜单栏后台循环。主线程只提交白名单操作并读取已脱敏的视图。"""
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from queue import Empty, SimpleQueue
import select
from threading import Event as Signal, Thread
import time

from . import inbox, usb
from .live import Pages, snapshot
from .monitor import Monitor
from .preferences import Preferences
from .state import Event, Task, Tasks
from .trace import Trace
from .verify import Verifier


@dataclass(frozen=True)
class View:
    task: Task = field(default_factory=lambda: Task("unknown"))
    rows: tuple = ()
    summary: str = "正在采样"
    page: str = "codex"
    connection: str = "正在启动"
    devices: tuple = ()
    reports: int = 0
    mismatches: int = 0
    boots: int = 0
    light: tuple | None = None
    age: int | None = None
    updated: float = 0
    metrics: dict = field(default_factory=dict)
    paired: str | None = None


class Board:
    """只向已配对的 USB 身份写入。确认收到本会话回传后才标为已连接。"""
    def __init__(self):
        self.trace = Trace(quiet=True)
        self.link = None
        self.devices = {}
        self.scan_at = 0
        self.ack = None

    def close(self):
        if self.link:
            try:
                self.link.close()
            except OSError:
                pass  # 拔线时系统可能已经回收了句柄。
        self.link = self.ack = None
        self.scan_at = 0

    def send(self, prefs, frame, now):
        if now >= self.scan_at:
            try:
                self.devices = usb.candidates()
            except OSError:
                self.devices = {}
            self.scan_at = now + 1
        path = prefs.locate(self.devices)
        if self.link and (self.link.path != path or self.link.identity[2] != prefs.serial):
            self.close()
        if not path:
            return "等待原板" if prefs.serial else "请选择设备"
        if not self.link:
            try:
                link = usb.Usb(path)
            except (ValueError, OSError):
                return "设备已断开"
            if link.identity != (*usb.BRIDGE, prefs.serial):
                return "设备身份不符"
            link.quiet = True
            self.link = link
        link = self.link
        link.send(frame, now)
        if not link.port:
            self.ack = None
            return "串口占用或断开，正在重试"
        if self.trace.session is not link.session:
            self.opened = now
            self.ack = None
        count = self.trace.matches
        self.trace.board(link)
        if self.trace.matches != count:
            self.ack = now
        if now - (self.ack if self.ack is not None else self.opened) > 9:
            self.close()
            return "未收到回传，重新连接"
        if not link.port or self.ack is None or now-self.ack > 5:
            return "等待设备回传"
        return "已连接"


class Observer:
    """端口和电源变化不销毁 Hook 入口，保留待回答的关联号。"""
    def __init__(self, prefs, stack):
        self.tasks = Tasks(source="hooks", verify=prefs.verify, recover=prefs.verify)
        self.socket = stack.enter_context(inbox.listen(verify=prefs.verify, recover=prefs.verify))
        stop = Signal()
        stack.callback(stop.set)
        self.verifier = Verifier(stop) if prefs.verify else None
        self.monitor = Monitor(badges=prefs.badges)
        self.monitor.start(stop)
        self.started = time.monotonic()

    def wake(self):
        if self.verifier:
            self.verifier.observe(Event("wake"))
        else:
            self.tasks.invalidate_unverified_work()

    def register(self, event, key):
        if not self.tasks.closed(event):
            self.verifier.register(event, key)

    def tick(self, now, prefs, dismiss):
        tasks, verify = self.tasks, self.verifier
        tasks.hold["completed"] = prefs.hold*1000
        ms = max(0, int((now-self.started)*1000))
        for number in dismiss:
            if not any(r.id == number and r.state == "failed" for r in tasks.rows()):
                continue
            event = tasks.dismiss(number)
            if event and verify:
                verify.observe(event)
        # 限制单轮处理量，事件密集时也保留 USB 发送机会。
        for _ in range(16):
            event = verify.poll() if verify else None
            if not event and select.select([self.socket], [], [], 0)[0]:
                event = inbox.receive(self.socket, self.register if verify else None, recover=bool(verify))
                if event and verify:
                    verify.observe(event)
            if not event:
                break
            tasks.update(ms, event)
        return tasks.update(ms), self.monitor.read()


class Runtime:
    def __init__(self, prefs):
        self.prefs = prefs
        self.commands = SimpleQueue()
        self.stop = Signal()
        self.view = View()
        self.worker = Thread(target=self._run, name="momo-observer", daemon=True)

    def start(self):
        self.worker.start()

    def close(self):
        self.stop.set()
        self.worker.join(timeout=3)

    def _run(self):
        board = Board()
        sleeping = False
        pages = None
        with ExitStack() as outer:
            outer.callback(board.close)
            generation = outer.enter_context(ExitStack())
            observer = None
            offset = time.time()-time.monotonic()
            while not self.stop.is_set():
                now = time.monotonic()
                current = time.time()-now
                # Mac 的单调时钟可能不包含睡眠。把跳过的时间计入完成提示有效期。
                gap = current-offset
                offset = current
                if observer and gap > .5:
                    observer.started -= gap
                waking = abs(gap) > 5 and not sleeping
                reset = False
                dismiss = []
                while True:
                    try:
                        action, value = self.commands.get_nowait()
                    except Empty:
                        break
                    if action == "prefs" and isinstance(value, Preferences):
                        reset |= (value.verify, value.badges) != (self.prefs.verify, self.prefs.badges)
                        self.prefs = value
                    elif action == "dismiss":
                        dismiss.append(value)
                    elif action == "reconnect":
                        board.close()
                    elif action in ("sleep", "wake"):
                        sleeping = action == "sleep"
                        waking = not sleeping
                        board.close()
                if reset:
                    generation.close()
                    board.close()
                    observer = pages = None
                    dismiss.clear()
                if sleeping:
                    if self.view.connection != "休眠中":
                        self.view = replace(self.view, connection="休眠中", age=None, light=None, updated=0)
                    self.stop.wait(.1)
                    continue
                if waking:
                    board.close()
                    if observer:
                        observer.wake()
                prefs = self.prefs
                try:
                    if not observer:
                        observer = Observer(prefs, generation)
                    if not pages or (pages.preference, pages.interval) != (prefs.page, prefs.interval):
                        pages = Pages(prefs.page, prefs.interval)
                    task, reading = observer.tick(now, prefs, dismiss)
                    page = pages.select(now, task, reading)
                    frame = snapshot(task, prefs.pet, prefs.brightness, page=page, reading=reading)
                    frame["light"] = prefs.light
                    try:
                        status = board.send(prefs, frame, now)
                    except OSError:
                        # 串口异常不能销毁独立的问答或核验记录。
                        board.close()
                        status = "串口断开，正在重试"
                    trace = board.trace
                    rows = observer.tasks.rows()
                    rows.extend(r for r in observer.tasks.completed_rows() if r.id != task.id)
                    self.view = View(
                        task=task, rows=tuple(rows), summary=reading.summary(), page=page,
                        connection=status, devices=tuple(board.devices), paired=prefs.locate(board.devices),
                        reports=trace.matches, mismatches=trace.mismatches, boots=trace.boots,
                        light=trace.last_light if board.ack is not None else None,
                        age=int(now-board.ack) if board.ack is not None else None,
                        updated=now, metrics=reading.metrics,
                    )
                except (OSError, ValueError) as exc:
                    generation.close()
                    board.close()
                    observer = None
                    reason = "观察入口已占用，请退出旧观察器" if isinstance(exc, BlockingIOError) else "连接异常，正在重试"
                    self.view = View(connection=reason, updated=now)
                    self.stop.wait(1)
                self.stop.wait(.1)
