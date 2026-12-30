"""假时钟驱动的无板演示。发送端只持有传输接口，结果从接收端读取。"""

from dataclasses import asdict, replace
from datetime import datetime, timedelta

from .device import TIMEOUT
from .protocol import Session
from .state import Event, Tasks

HEARTBEAT = 2000


class Demo:
    def __init__(self, pet, link):
        self.pet = pet
        self.link = link
        self.tasks = Tasks(known_idle=True)
        self.session = Session()
        self.connected = True
        self.origin = datetime.now()
        self.last = None
        self.next_send = 0
        self.muted = None

    def step(self, ms: int, event: Event):
        task = self.tasks.update(ms, event)
        if not event.child:
            if event.kind == "switch":
                self.pet = "neon" if self.pet == "cat" else "cat"
            elif event.kind == "disconnect":
                self.connected = False
            elif event.kind == "reconnect" and not self.connected:
                self.connected = True
                self.session = Session()
                self.muted = task.notice
                self.last = None

        if not self.connected:
            return
        if task.notice is not None and task.notice == self.muted:
            task = replace(task, notice=None)
        if (task, self.pet) == self.last and ms < self.next_send:
            return
        snapshot = {
            "clock": (self.origin + timedelta(milliseconds=ms)).strftime("%H:%M"),
            "mode": "demo", "pet": self.pet, "page": "codex", "brightness": 90,
            "task": asdict(task),
            "metrics": {"cpu": 32, "ram": 68, "battery": 86},
            "apps": {"wechat": 3, "mail": None, "messages": 0},
        }
        self.link.write(self.session.packet(snapshot), ms)
        self.last = task, self.pet
        self.next_send = ms + HEARTBEAT

    def play(self, timeline):
        self.step(0, Event("tick"))
        yield 0
        previous = 0
        for ms, event in timeline:
            if not self.connected:
                # 即使场景跳过断线期间的所有 tick，也显示超时瞬间。
                timeout = self.next_send - HEARTBEAT + TIMEOUT
                if previous < timeout < ms:
                    yield timeout
            while self.connected:
                due = min(self.next_send, self.tasks.next_expiry() or self.next_send)
                if due >= ms:
                    break
                self.step(due, Event("tick"))
                yield due
            self.step(ms, event)
            previous = ms
            yield ms


def describe(device, ms):
    device.tick(ms)
    if device.frame is None:
        return f"{ms:>6} ms  虚拟设备 {device.state}  时钟和指标已清空"
    frame = device.frame
    task = frame["task"]
    name = "像素橘猫" if frame["pet"] == "cat" else "电子表情"
    elapsed = "—" if task["elapsed_s"] is None else f"{task['elapsed_s']}s"
    return (f"{ms:>6} ms  seq={frame['seq']:<2} {frame['pet']:<4} {name}  "
            f"{device.state:<9} {task['id'] or '—':<3} 活跃={task['active']} "
            f"等待={task['waiting']} 完成={task['completed']} 用时={elapsed} 提醒={task['notice'] or '—'} "
            f"累计播放={device.plays}")
