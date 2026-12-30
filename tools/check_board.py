"""实机诊断。仅发送合成场景，仅输出符合 MomoDesk 白名单的回传统计。"""
import argparse
import time

from momodesk.live import Pages, snapshot
from momodesk.monitor import Reading
from momodesk.protocol import PAGES
from momodesk.state import Event, Tasks
from momodesk.trace import REPORT, STATES, Trace
from momodesk.usb import Usb, slideshow, _open, candidates


def performance(port):
    """合成任务和指标。逐步等到板端确认页面与状态后再推进。"""
    link, trace = Usb(port), Trace()
    link.quiet = True
    tasks, pages = Tasks(), Pages("performance")
    scene = [
        (Event("start", "a"), "running", "performance"),
        (Event("wait", "a", "q"), "waiting", "codex"),
        (Event("resolve", "a", "q"), "running", "performance"),
        (Event("failed", "a"), "failed", "codex"),
        # 单独一次失败不代表已确认空闲，已查看后恢复性能页并保留未知提示。
        (Event("seen", "a"), "unknown", "performance"),
        (Event("idle"), "idle", "performance"),
    ]
    start = time.monotonic()
    try:
        for i, (event, state, target) in enumerate(scene):
            now = time.monotonic()
            task = tasks.update(int((now-start)*1000), event)
            metrics = dict(cpu=38, ram=82, ram_used_mib=13435, ram_total_mib=16384,
                           cpu_history=[12, 15, 28, 73, 52, 38],
                           battery=72 if i < 4 else None, power="charging" if i < 4 else None)
            reading = Reading(metrics, dict(wechat=None, mail=None, messages=None), {})
            page = pages.select(now, task, reading)
            if (task.state, page) != (state, target):
                print(f"第 {i+1} 步主机状态或页面不符，收到 {task.state} {page}")
                return 1
            value = snapshot(task, "neon", 60, reading=reading, page=page)
            value["mode"] = "demo"
            end = now + 9
            count = trace.matches
            while time.monotonic() < end:
                link.send(value, time.monotonic())
                trace.board(link)
                if not link.port or trace.mismatches:
                    return 1
                if (trace.matches > count and STATES[trace.last_report[0]] == state
                        and PAGES[trace.last_page] == target):
                    break
                time.sleep(.1)
            else:
                return 1
        print("已核对性能页、等待抢占、恢复、异常抢占和已查看后恢复")
        return 0
    finally:
        link.close()
        trace.summary()


def hold(port):
    """用真实时钟走完两分钟，中途换肤并核对设备提醒计数。"""
    tasks, link, trace = Tasks(), Usb(port), Trace()
    start = time.monotonic()
    tasks.update(0, Event("start", "a"))
    finished = before = None
    confirmed = set()
    previous = None
    try:
        while (now := time.monotonic()) - start < 140:
            ms = int((now - start) * 1000)
            event = Event("tick")
            if finished is None and before is not None:
                finished = ms
                event = Event("completed", "a")
            age = ms - finished if finished is not None else -1
            task = tasks.update(ms, event)
            expected = "running" if age < 0 else "completed" if age < 120_000 else "idle"
            if task.state != expected:
                return 1
            if previous != expected:
                print(f"主机 {expected} 完成后 {age} ms" if age >= 0 else "主机 running", flush=True)
                previous = expected
            value = snapshot(task, "cat" if age < 60_000 else "neon", 60)
            value["mode"] = "demo"
            link.send(value, now)
            if not link.port:
                return 1
            count = trace.matches
            trace.board(link)
            if trace.mismatches or not link.port:
                return 1
            if trace.matches > count:
                state, pet, plays, _ = trace.last_report
                if STATES[state] == "running":
                    before = plays
                elif before is None or plays != before + 1:
                    return 1
                elif STATES[state] == "completed" and age < 120_000:
                    confirmed.add(pet)
                elif STATES[state] == "idle" and age >= 120_000:
                    print("休息回报已收到，累计新增提醒", plays - before)
                    return 0 if confirmed == {0, 1} else 1
            time.sleep(0.05)
    finally:
        trace.summary()
        link.close()
    return 1


def run(port):
    link = Usb(port)
    states = set()
    pages = set()
    levels = set()
    counts = []
    previous = bytearray()
    start = time.monotonic()
    reports = 0
    try:
        while (now := time.monotonic()) - start < 80:
            second = int(now - start)
            brightness = (10, 50, 100)[second // 8 % 3]
            page = "codex" if second < 72 else ("performance" if second < 76 else "unread")
            value = slideshow("cat", second, brightness, page)
            if value:
                link.send(value, now)
            if link.port:
                previous.extend(link.port.read(512))
                while b"\n" in previous:
                    raw, _, previous = previous.partition(b"\n")
                    match = REPORT.fullmatch(raw.strip())
                    if not match:
                        continue
                    seq, state, pet, page, level, plays, fps, psram, missing = map(int, match.groups())
                    if missing or not 7000000 <= psram <= 8388608:
                        raise RuntimeError(f"字形缺失={missing}, PSRAM={psram}")
                    print(f"{second}s 设备 seq={seq} state={state} pet={pet} page={page} "
                          f"psram={psram} bl={level}% plays={plays} fps={fps/10}", flush=True)
                    states.add((pet, state))
                    pages.add(page)
                    levels.add(level)
                    counts.append(plays)
                    reports += 1
                if len(previous)>1024:
                    previous.clear()
            time.sleep(0.05)
    finally:
        link.close()
    print("已发送", link.sent, "板端报告", reports, "状态", sorted(states), "页", sorted(pages))
    required = {(pet, state) for pet in range(2) for state in range(8)}
    ok = (required <= states and pages == {0, 1, 2} and {10, 50, 100} <= levels
          and counts and counts[-1] - counts[0] == 4 and counts == sorted(counts))
    return 0 if ok else 1


def replug(port):
    """由用户拔插。用板端新会话报告确认恢复，绝不自动切往其他路径。"""
    link = Usb(port)
    start = time.monotonic()
    gone = False
    buffer = bytearray()
    try:
        link.send(slideshow("cat", 3, 60, "codex"), start)
        if not link.port:
            return 1
        try:
            second = _open(port)
        except OSError:
            print("第二个串口持有者被拒绝，等待拔插", flush=True)
        else:
            second.close()
            return 1
        while (now := time.monotonic()) - start < 300:
            if not gone and port not in candidates():
                gone = True
                buffer.clear()
                link.close()
                print("已检测到拔出", flush=True)
            value = slideshow("neon" if gone else "cat", 3, 60, "codex")
            link.send(value, now)
            if gone and link.port:
                try:
                    buffer.extend(link.port.read(512))
                except OSError:
                    link.close()
                while b"\n" in buffer:
                    line, _, buffer = buffer.partition(b"\n")
                    match = REPORT.fullmatch(line.strip())
                    if match:
                        seq, state, pet, _, _, plays, _, _, _ = map(int, match.groups())
                        if 0 < seq <= link.session.seq and (state, pet, plays) == (0, 1, 0):
                            print("重连后设备已显示电子表情运行状态，旧提醒未重播")
                            return 0
                if len(buffer) > 1024:
                    buffer.clear()
            time.sleep(0.2)
    finally:
        link.close()
    print("未确认拔插恢复")
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replug", action="store_true")
    mode.add_argument("--performance", action="store_true", help="验证固定性能页与任务抢占")
    mode.add_argument("--hold", action="store_true", help="真机验证两分钟完成提示和自动休息")
    args = parser.parse_args()
    if args.performance:
        raise SystemExit(performance(args.port))
    if args.hold:
        raise SystemExit(hold(args.port))
    raise SystemExit(replug(args.port) if args.replug else run(args.port))
