"""只输出白名单事件、临时编号和板端统计，不存储原始事件。"""
from collections import Counter, deque
from datetime import datetime
import re

from .hook import KINDS

REPORT = re.compile(
    rb"MOMO seq=(\d{1,10}) state=([0-8]) pet=([01]) page=([012]) bl=(\d{1,3}) "
    rb"plays=(\d{1,10}) fps10=(\d{1,6}) psram=(\d{1,10}) missing=([01])"
)
STATES = ("running", "completed", "waiting", "failed", "idle", "offline", "stopped",
          "unknown", "connecting")
NAMES = {value: key for key, value in KINDS.items()}
OTHER = {"start", "completed", "failed", "lost", "idle", "wait", "resolve", "interrupted",
         "check_pending", "check_unmatched", "check_unavailable", "check_active", "uncertain"}


def log(message):
    print(datetime.now().strftime("%H:%M:%S.%f")[:-3], message, flush=True)


class Trace:
    def __init__(self):
        self.events = Counter()
        self.buffer = bytearray()
        self.session = None
        self.frames = deque(maxlen=32)
        self.matches = self.mismatches = 0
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
            f"活跃={task.active} 等待={task.waiting}")

    def board(self, link):
        if not link.port:
            return
        if self.session is not link.session:
            self.session = link.session
            self.frames.clear()
            self.buffer.clear()
            self.last_report = None
        if not self.frames or self.frames[-1][0] != self.session.seq:
            value = link.last
            self.frames.append((self.session.seq, value["task"]["state"],
                                int(value["pet"] == "neon"), 0, value["brightness"]))
        try:
            self.buffer.extend(link.port.read(512))
        except OSError:
            link.close()
            log("板端回传断开")
            return
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            report = REPORT.fullmatch(line.removesuffix(b"\r"))
            if not report:
                continue
            seq, state, pet, page, level, plays, _, _, missing = map(int, report.groups())
            expected = next((row for row in self.frames if row[0] == seq), None)
            if not expected:
                continue
            ok = expected == (seq, STATES[state], pet, page, level) and not missing
            self.matches += int(ok)
            self.mismatches += int(not ok)
            signature = (state, pet, plays, ok)
            if signature != self.last_report:
                log(f"板端{'匹配' if ok else '不符'} seq={seq} {STATES[state]} 累计提醒={plays}")
                self.last_report = signature
        if len(self.buffer) > 256:
            self.buffer.clear()

    def summary(self):
        counts = " ".join(f"{name}={count}" for name, count in self.events.items())
        log(f"统计 {counts or '无事件'} · 板端匹配={self.matches} 不符={self.mismatches}")
