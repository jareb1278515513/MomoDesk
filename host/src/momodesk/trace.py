"""只输出白名单事件、临时编号和板端统计，不存储原始事件。"""
from collections import Counter, deque
from datetime import datetime
import re

from .hook import KINDS
from .protocol import PAGES

REPORT = re.compile(
    rb"MOMO seq=(\d{1,10}) state=([0-8]) pet=([01]) page=([012]) bl=(\d{1,3}) "
    rb"plays=(\d{1,10}) fps10=(\d{1,6}) psram=(\d{1,10}) missing=([01])"
)
LIGHT_REPORT = re.compile(rb"MOMO light seq=(\d{1,10}) enabled=([01]) on=([01])")
PERF_REPORT = re.compile(
    rb"MOMO perf seq=(\d{1,10}) cpu=(-?\d{1,3}) ram=(-?\d{1,3}) battery=(-?\d{1,3}) "
    rb"power=([0-3]) used=(\d{1,8}) total=(\d{1,8}) samples=(\d{1,2})"
)
TASK_REPORT = re.compile(
    rb"MOMO tasks seq=(\d{1,10}) running=(\d{1,5}) waiting=(\d{1,5}) aliasLen=(\d{1,2})"
    rb"(?: completed=(\d{1,5}))?"
)
STATES = ("running", "completed", "waiting", "failed", "idle", "offline", "stopped",
          "unknown", "connecting")
NAMES = {value: key for key, value in KINDS.items()}
OTHER = {"start", "completed", "failed", "lost", "idle", "wait", "resolve", "interrupted",
         "check_pending", "check_unmatched", "check_unavailable", "check_active",
         "check_degraded", "check_incomplete", "uncertain", "excluded", "superseded"}


def log(message):
    print(datetime.now().strftime("%H:%M:%S.%f")[:-3], message, flush=True)


class Trace:
    def __init__(self, *, quiet=False):
        self.quiet = quiet
        self.events = Counter()
        self.buffer = bytearray()
        self.session = None
        self.light_matches = self.boots = 0
        self.last_light = None
        self.frames = deque(maxlen=32)
        self.matches = self.mismatches = 0
        self.task_matches = self.perf_matches = 0
        self.last_page = None
        self.batch_matches = 0
        self.last_counts = None
        self.last_report = None

    def record(self, tasks, event, task):
        if event.kind == "tick":
            return
        name = NAMES.get(event.kind) if event.source == "hooks" else None
        if not name and event.kind in OTHER:
            name = event.kind
        if not name:
            return
        turn = tasks.turns.get((event.source, event.session, event.turn))
        origin = f"T{turn.number}" if turn else "—"
        self.events[name] += 1
        log(f"事件 {origin} {name} · 主显示 {task.id or '—'} {task.state} "
            f"活跃={task.active} 等待={task.waiting} 完成={task.completed}")

    def board(self, link):
        if not link.port:
            return
        if self.session is not link.session:
            self.session = link.session
            self.frames.clear()
            self.last_light = None
            self.buffer.clear()
            self.last_report = None
            self.last_page = None
            self.last_counts = None
        if not self.frames or self.frames[-1][0] != self.session.seq:
            value = link.last
            task = value["task"]
            waiting = task.get("waiting", 0)
            counts = (task.get("active", 0)-waiting, waiting, len(task.get("project") or ""),
                      task.get("completed"))
            page = PAGES.index(value.get("page", "codex"))
            perf = None
            if page == 1:
                m = value["metrics"]
                levels = tuple(-1 if m[k] is None else m[k] for k in ("cpu", "ram", "battery"))
                perf = (*levels, (None, "charging", "ac", "battery").index(m.get("power")),
                        m.get("ram_used_mib", 0), m.get("ram_total_mib", 0), len(m.get("cpu_history", [])))
            self.frames.append((self.session.seq, task["state"], int(value["pet"] == "neon"),
                                page, value["brightness"], value.get("light", True), perf, counts))
        try:
            self.buffer.extend(link.port.read(512))
        except OSError:
            link.close()
            if not self.quiet:
                log("板端回传断开")
            return
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            line = line.removesuffix(b"\r")
            if line.startswith(b"ESP-ROM:esp32s3"):
                self.boots += 1
            light = LIGHT_REPORT.fullmatch(line)
            if light:
                seq, enabled, on = map(int, light.groups())
                expected = next((row for row in self.frames if row[0] == seq), None)
                if expected:
                    ok = expected[-3] == bool(enabled) and (enabled or not on)
                    self.light_matches += int(ok)
                    self.mismatches += int(not ok)
                    self.last_light = (seq, enabled, on)
                continue
            perf = PERF_REPORT.fullmatch(line)
            if perf:
                seq, *fields = map(int, perf.groups())
                expected = next((row for row in self.frames if row[0] == seq), None)
                if expected:
                    ok = expected[-2] == tuple(fields)
                    self.perf_matches += int(ok)
                    self.mismatches += int(not ok)
                    if not self.quiet:
                        log(f"板端性能{'匹配' if ok else '不符'} seq={seq} 趋势采样数={fields[-1]}")
                continue
            details = TASK_REPORT.fullmatch(line)
            if details:
                seq, running, waiting, length = map(int, details.groups()[:4])
                done = int(details[5]) if details[5] is not None else None
                expected = next((row for row in self.frames if row[0] == seq), None)
                if expected:
                    counts = (running, waiting, length, done)
                    # 老板端只报告前 3 项，不能把缺少的统计当作 0 项完成。
                    ok = expected[-1][:3] == counts[:3] and (done is None or expected[-1][3] == done)
                    self.task_matches += int(ok)
                    self.batch_matches += int(ok and done is not None)
                    self.mismatches += int(not ok)
                    if not self.quiet and (not ok or counts != self.last_counts):
                        log(f"板端任务{'匹配' if ok else '不符'} 运行={running} 等待={waiting} "
                            f"完成={done if done is not None else '—'} 简称长度={length}")
                    self.last_counts = counts
                continue
            report = REPORT.fullmatch(line)
            if not report:
                continue
            seq, state, pet, page, level, plays, _, _, missing = map(int, report.groups())
            expected = next((row for row in self.frames if row[0] == seq), None)
            if not expected:
                continue
            ok = expected[:5] == (seq, STATES[state], pet, page, level) and not missing
            self.matches += int(ok)
            self.mismatches += int(not ok)
            signature = (state, pet, plays, ok)
            if signature != self.last_report or page != self.last_page:
                self.last_page = page
                if not self.quiet:
                    log(f"板端{'匹配' if ok else '不符'} seq={seq} {STATES[state]} {PAGES[page]} 累计提醒={plays}")
                self.last_report = signature
        if len(self.buffer) > 256:
            self.buffer.clear()

    def summary(self):
        counts = " ".join(f"{name}={count}" for name, count in self.events.items())
        log(f"统计 {counts or '无事件'} · 板端匹配={self.matches} 任务统计匹配={self.task_matches} "
            f"含完成数={self.batch_matches} 性能匹配={self.perf_matches} 不符={self.mismatches}")
