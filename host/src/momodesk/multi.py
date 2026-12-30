"""三轮并发的合成演示。无须 Codex、配置文件或开发板。"""
import time

from .dashboard import Dashboard
from .live import snapshot
from .state import Tasks, Event
from .trace import Trace
from .usb import Usb


SCENE = (
    (0, Event("start", "a", project="ESP32")),
    (0, Event("start", "b", project="MyLifeOS")),
    (0, Event("start", "c", project="Python")),
    (7, Event("wait", "b", "question")),
    (12, Event("wait", "c", "approval")),
    (17, Event("resolve", "b", "question")),
    (22, Event("resolve", "c", "approval")),
    (27, Event("completed", "a")),
    (27, Event("completed", "b")),
    (27, Event("completed", "c")),
)
END = 32


def run(args):
    tasks = Tasks()
    trace = Trace(quiet=True)
    link = Usb(args.port) if args.port else None
    if link:
        link.quiet = True
    index = 0
    confirmed = []
    start = time.monotonic()
    try:
        with Dashboard().screen() as panel:
            while (now := time.monotonic()) - start < END:
                ms = int((now - start) * 1000)
                while index < len(SCENE) and SCENE[index][0]*1000 <= ms:
                    second, event = SCENE[index]
                    tasks.update(second*1000, event)
                    index += 1
                task = tasks.update(ms)
                status = "仅 Mac"
                if link:
                    value = snapshot(task, args.pet, 60)
                    value["mode"] = "demo"
                    link.send(value, now)
                    before = trace.task_matches
                    trace.board(link)
                    if trace.task_matches > before and confirmed[-1:] != [trace.last_counts]:
                        confirmed.append(trace.last_counts)
                    status = "串口已发送" if link.port else "串口重连中"
                panel.update(tasks, task, "演示 · " + status)
                time.sleep(0.1)
    finally:
        if link:
            link.close()
            trace.summary()
    expected = [(3, 0, 5), (2, 1, 8), (1, 2, 8), (2, 1, 6), (3, 0, 5), (0, 0, 6)]
    if link and (not trace.matches or trace.mismatches or confirmed != expected):
        print("未完整确认六个阶段，请检查串口和板端版本。")
        return 1
    return 0
