"""前台观察器。每次只使用一个来源，默认仅在终端显示匿名状态。"""
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime
import json
import os
from queue import Empty, Queue
import select
import sys
from threading import Event as Signal, Thread
import time

from . import inbox, server
from .dashboard import Dashboard
from .monitor import Monitor
from .protocol import PAGES
from .state import Event, Tasks
from .trace import Trace, log
from .usb import Usb

# 打开串口后的前三次 2 秒心跳覆盖设备启动期间可能丢失的首帧。
USB_STARTUP_SECONDS = 6.5


def exec_events(lines):
    """一次 codex exec --json 只关联本次调用，不沿用其中的任何真实标识。"""
    active = None
    number = 0
    for raw in lines:
        try:
            row = json.loads(raw)
            if not isinstance(row, dict):
                break
        except (ValueError, RecursionError):
            break
        kind = row.get("type")
        if kind == "turn.started":
            if active:
                break
            number += 1
            active = str(number)
            yield Event("start", active, source="exec")
        elif active and kind in ("turn.completed", "turn.failed"):
            yield Event(kind.split(".")[1], active, source="exec")
            active = None
    if active:
        yield Event("lost", source="exec")


class Pages:
    """只决定本帧画面，不参与任务排序、批次和灯光通知。"""
    def __init__(self, preference, interval=10):
        self.interval = interval
        self.preference = preference
        self.current = "codex"
        self.deadline = None

    def select(self, now, task, reading):
        if task.state in ("waiting", "failed"):
            self.deadline = None
            return "codex"
        if self.preference != "auto":
            return self.preference
        if task.state not in ("idle", "unknown"):
            self.deadline = None
            return "codex"
        available = {"codex"}
        if any(reading.metrics.get(k) is not None for k in ("cpu", "ram", "battery")):
            available.add("performance")
        if any(v is not None for v in reading.apps.values()):
            available.add("unread")
        if self.deadline is None:
            self.current = "codex"
            self.deadline = now + self.interval
        elif now >= self.deadline or self.current not in available:
            index = PAGES.index(self.current)
            self.current = next(p for p in PAGES[index+1:] + PAGES if p in available)
            self.deadline = now + self.interval
        return self.current


def snapshot(task, pet, brightness, *, page="codex", reading=None):
    return {"mode": "live", "clock": datetime.now().strftime("%H:%M"), "pet": pet,
            "page": page, "brightness": brightness, "task": asdict(task),
            "metrics": reading.metrics if reading else dict.fromkeys(("cpu", "ram", "battery")),
            "apps": reading.apps if reading else dict.fromkeys(("wechat", "mail", "messages"))}


def apply(tasks, now, event):
    return tasks.update(now, event)


def _reader(queue):
    try:
        # 管道仍在写入时也允许限时退出，避免读线程持有解释器的 stdin 缓冲锁。
        with open(sys.stdin.fileno(), "rb", closefd=False) as stream:
            for event in exec_events(stream):
                queue.put(event)
    except OSError:
        queue.put(Event("lost", source="exec"))
    finally:
        queue.put(None)


def run(args):
    recover = getattr(args, "recover", False)
    tasks = Tasks(source=args.source, recover=recover, verify=getattr(args, "verify", False))
    start = time.monotonic()
    deadline = start + args.seconds if args.seconds else float("inf")
    link = Usb(args.port) if args.port else None
    queue = Queue(maxsize=128)
    stop = Signal()
    last = None
    trace = Trace() if getattr(args, "command", None) == "trace" else None
    verifier = None
    with ExitStack() as stack:
        if link:
            stack.callback(link.close)
        stack.callback(stop.set)
        if args.source == "hooks":
            sock = stack.enter_context(inbox.listen(verify=args.verify, recover=recover))
            if args.verify:
                from .verify import Verifier
                verifier = Verifier(stop)
                scope = "可从后续模型请求接续主轮次" if recover else "仅关联新主轮次"
                print(f"已启用本机元数据核验 · {scope}", flush=True)
        elif args.source == "exec":
            Thread(target=_reader, args=(queue,), daemon=True).start()
        elif args.source == "server":
            Thread(target=server.watch, args=(queue, stop), daemon=True).start()
        monitor = Monitor(metrics=getattr(args, "metrics", False), badges=getattr(args, "badges", False))
        monitor.start(stop)
        pages = Pages(getattr(args, "page", "codex"))
        if trace:
            stack.callback(trace.summary)
        print(f"只读观察 {args.source} · 按 Ctrl+C 退出", flush=True)
        panel = None
        if not trace and (args.source == "hooks" or sys.stdout.isatty()):
            panel = stack.enter_context(Dashboard().screen(controls=args.source == "hooks"))
            if link:
                link.quiet = True

        def register(event, key):
            if not tasks.closed(event):
                verifier.register(event, key)

        last_summary = None
        keyboard = panel.keyboard if panel else None
        inputs = [sock] if args.source == "hooks" else []
        if keyboard is not None:
            inputs.append(keyboard)
        event = Event("tick")
        eof = False
        while True:
            now = time.monotonic()
            ms = int((now-start)*1000)
            task = apply(tasks, ms, event)
            if trace:
                trace.record(tasks, event, task)
            if last is None or (task.state, task.id, task.active, task.waiting, task.completed) != (
                last.state, last.id, last.active, last.waiting, last.completed
            ):
                message = (f"{task.state} {task.id or '—'} 活跃={task.active} "
                           f"等待={task.waiting} 完成={task.completed}")
                if trace:
                    log(message)
                elif not panel and args.source != "mac":
                    print(message, flush=True)
                last = task
            reading = monitor.read()
            page = pages.select(now, task, reading)
            if link:
                link.send(snapshot(task, args.pet, args.brightness, page=page, reading=reading), now)
                if trace:
                    trace.board(link)
            if panel:
                connection = "仅 Mac" if not link else ("串口已发送" if link.port else "串口重连中")
                if (panel.tty or args.source == "mac") and monitor.sources:
                    panel.monitor = reading.summary()
                    connection += " · " + page
                if args.source == "mac":
                    panel.performance(connection)
                else:
                    panel.update(tasks, task, connection)
            elif args.source == "mac" and not trace:
                summary = reading.summary()
                if summary != last_summary:
                    print(summary, flush=True)
                    last_summary = summary
            drained = not link or (now - start >= USB_STARTUP_SECONDS and not tasks.next_expiry())
            if now >= deadline or (eof and drained):
                if trace and link and (not link.port or not trace.matches or trace.mismatches):
                    return 1
                if (trace and link and args.source == "mac" and pages.preference == "performance"
                        and not trace.perf_matches):
                    log("尚未收到性能字段回报，请核对固件版本或增加观察时长")
                    return 1
                return int(link is not None and not link.sent)
            event = Event("tick")
            if args.source == "hooks":
                checked = verifier.poll() if verifier else None
                if checked:
                    event = checked
                else:
                    ready = select.select(inputs, [], [], 0.1)[0]
                    if keyboard in ready:
                        key = os.read(keyboard, 1)
                        if not key:
                            return 0
                        event = panel.keypress(key, tasks) or event
                    elif sock in ready:
                        event = inbox.receive(sock, register if verifier else None, recover=recover) or event
                    if verifier:
                        verifier.observe(event)
            else:
                try:
                    item = queue.get(timeout=0.1)
                    if item is None:
                        eof = True
                    else:
                        event = item
                except Empty:
                    pass
