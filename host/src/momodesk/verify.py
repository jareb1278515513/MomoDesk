"""按已观察的主轮次核验结构化元数据。查询只在辅助线程进行。"""
from dataclasses import dataclass, field, replace
import hashlib
from queue import Queue, Empty, Full
from threading import Thread
import time

from . import server
from .state import Event


@dataclass
class Target:
    start: Event
    key: str = field(repr=False)
    since: float = field(default_factory=time.time)
    flags: set = field(default_factory=set)
    reason: str = ""
    due: float = 0
    retire: float | None = None

    def sample(self, client):
        # 只读当前会话最近四个轮次的元数据，绝不按时间相近猜测对应关系。
        data = client.call("thread/turns/list", {
            "threadId": self.key, "itemsView": "notLoaded", "limit": 4, "sortDirection": "desc"
        })["data"]
        for i, row in enumerate(data):
            if row.get("itemsView") != "notLoaded" or row.get("items"):
                raise server.Unavailable
            if hashlib.sha256(row["id"].encode()).hexdigest() != self.start.turn:
                continue
            state, end = row["status"], row.get("completedAt")
            begin = row.get("startedAt")
            if (state in ("completed", "failed") and type(end) is int
                    and type(begin) is int and 0 < begin <= end <= time.time() + 1
                    and end >= self.since - 1
                    and (state != "completed" or not row.get("error"))):
                return state, end
            if state in ("completed", "failed") and end is not None:
                return "conflict", None
            if i > 0 or (state == "interrupted" and end is not None):
                return "uncertain", None
            # 未加载的历史可能将进行中的任务标为 interrupted，不能据此判停。
            if i == 0 and state == "inProgress" and self.key in client.loaded():
                current = client.status(self.key)
                if current and current[0] == "active" and client.latest(self.key) == (row["id"], state):
                    return "active", current[1]
            return "pending", None
        return "unmatched", None


class Verifier:
    def __init__(self, stop):
        self.stop = stop
        self.input = Queue(maxsize=64)
        self.output = Queue(maxsize=128)
        self.targets = {}
        Thread(target=self._run, daemon=True).start()

    def register(self, event, key):
        try:
            self.input.put_nowait(Target(event, key))
        except Full:
            pass  # 拥塞时降级为仅观察 Hook，不能拖慢串口心跳。

    def observe(self, event):
        if event.kind not in ("stopped", "Stop", "attempt"):
            return
        try:
            self.input.put_nowait(event)
        except Full:
            pass

    def _track(self, item):
        event = item.start if isinstance(item, Target) else item
        tag = event.session, event.turn
        if isinstance(item, Target):
            if len(self.targets) < 64:
                self.targets.setdefault(tag, item)
        elif item.kind == "stopped":
            self.targets.pop(tag, None)
        elif tag in self.targets:
            target = self.targets[tag]
            target.retire = time.monotonic() + 30 if item.kind == "Stop" else None
            if item.kind == "Stop":
                target.due = 0

    def _update(self, target, reason, value):
        start = target.start
        if reason in ("completed", "failed"):
            self.targets.pop((start.session, start.turn), None)
            self.output.put((replace(start, kind=reason), value))
            return
        if reason in ("conflict", "uncertain"):
            self.targets.pop((start.session, start.turn), None)
            self.output.put((replace(start, kind="uncertain"), None))
            return
        if reason != target.reason:
            target.reason = reason
            self.output.put((replace(start, kind="check_" + reason), None))
        if reason == "active":
            for kind, flags in (("wait", value-target.flags), ("resolve", target.flags-value)):
                for flag in sorted(flags):
                    self.output.put((replace(start, kind=kind, request=flag), None))
            target.flags = value
        elif target.flags:
            self.output.put((replace(start, kind="uncertain"), None))
            target.flags.clear()

    def _run(self):
        while not self.stop.is_set():
            try:
                self._track(self.input.get(timeout=0.15))
                while not self.input.empty():
                    self._track(self.input.get_nowait())
            except Empty:
                pass
            now = time.monotonic()
            for target in list(self.targets.values()):
                if target.retire is not None and now >= target.retire:
                    self._update(target, "uncertain", None)
            due = [t for t in self.targets.values() if t.due <= now]
            if not due:
                continue
            try:
                with server.connect() as conn:
                    client = server.Metadata(conn)
                    for target in due:
                        if self.stop.is_set():
                            return
                        try:
                            result = target.sample(client)
                        except Exception:
                            result = "unavailable", None
                        self._update(target, *result)
            except Exception:
                for target in due:
                    self._update(target, "unavailable", None)
            for target in due:
                target.due = time.monotonic() + (3 if target.reason == "unavailable" else 1)

    def poll(self):
        try:
            event, end = self.output.get_nowait()
        except Empty:
            return None
        if end is not None:
            return replace(event, age_ms=max(0, int((time.time()-end)*1000)))
        return event
