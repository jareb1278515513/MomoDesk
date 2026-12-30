"""五轮并发的合成演示。无须 Codex、配置文件或开发板。"""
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
    (0, Event("start", "d", project="ESP32")),
    (0, Event("start", "e", project="Python")),
    (6, Event("completed", "d")),
    (6, Event("completed", "e")),
    (10, Event("wait", "b", "question")),
    (14, Event("wait", "c", "approval")),
    (18, Event("completed", "a")),
    (22, Event("resolve", "b", "question")),
    (26, Event("resolve", "c", "approval")),
    (30, Event("completed", "b")),
    (34, Event("completed", "c")),
)
END = 38


def run(args):
    tasks = Tasks()
    trace = Trace(quiet=True)
    link = Usb(args.port) if args.port else None
    if link:
        link.quiet = True
    index = 0
    confirmed = []
    baseline = None
    reminders_ok = True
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
                    if trace.last_report:
                        state, _, plays, _ = trace.last_report
                        if baseline is None:
                            baseline = plays
                        reminders_ok &= plays - baseline == int(state == 1)
                    if trace.task_matches > before and confirmed[-1:] != [trace.last_counts]:
                        confirmed.append(trace.last_counts)
                    status = "串口已发送" if link.port else "串口重连中"
                panel.update(tasks, task, "演示 · " + status)
                time.sleep(0.1)
    finally:
        if link:
            link.close()
            trace.summary()
    # 运行、等待、主任务简称字节数、完成。
    expected = [(5,0,5,0), (3,0,5,2), (2,1,8,2), (1,2,8,2), (0,2,8,3),
                (1,1,6,3), (2,0,8,3), (1,0,6,4), (0,0,6,5)]
    if link and (not trace.matches or trace.mismatches or confirmed != expected
                 or not reminders_ok or not trace.last_report or trace.last_report[0] != 1):
        print("未完整确认九个阶段和提醒次数，请检查串口和板端版本。")
        return 1
    if link:
        print("九个阶段均已核对，只有最后一项完成时触发提醒。")
    return 0
