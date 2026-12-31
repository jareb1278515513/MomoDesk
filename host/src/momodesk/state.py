"""主轮次归并。时间由调用方注入，单位为单调毫秒。"""

from dataclasses import dataclass, field

from .batch import Batch

HOLD_MS = {"completed": 120_000, "stopped": 3_000}
# 桌面问答可能在发出卡片后立即返回，不能把这个回调当成用户已回答。
QUICK_RETURN_MS = 1_000
UNKNOWN_ROW_MS = 30_000
TERMINAL = {"completed", "failed", "stopped", "interrupted"}
TURN_EVENTS = TERMINAL | {
    "start", "permission", "wait", "resolve", "tool_error", "seen", "Stop", "stop", "uncertain",
}


@dataclass(frozen=True)
class Event:
    kind: str
    turn: str = field(default="", repr=False)
    request: str = field(default="", repr=False)
    session: str = field(default="default", repr=False)
    source: str = field(default="demo", repr=False)
    event_id: str = field(default="", repr=False)
    seq: int | None = None
    child: bool = False
    age_ms: int = 0
    project: str | None = None
    latest: bool = False


@dataclass(frozen=True)
class Task:
    state: str
    id: str | None = None
    active: int = 0
    waiting: int = 0
    elapsed_s: int | None = None
    notice: str | None = None
    project: str | None = None
    completed: int = 0


@dataclass(frozen=True)
class TaskRow:
    id: str
    project: str | None
    state: str
    elapsed_s: int | None
    quiet_s: int | None = None
    detail: str = ""
    conversation: str = ""


@dataclass
class _Turn:
    number: int
    project: str | None = None
    start: int | None = None
    end: int | None = None
    state: str = "unknown"
    pending: dict[str, int] = field(default_factory=dict)
    events: set[str] = field(default_factory=set)
    seq: int = -1
    seen: bool = False
    notice: str | None = None
    last_ms: int | None = None
    degraded: bool = False
    resumed: bool = False
    admitted: bool = True
    conversation: str = ""
    hide_at: int | None = None

    def retire(self, now):
        self.state, self.end = "idle", now
        self.pending.clear()
        self.events.clear()
        self.project = None

    def unknown(self, now, *, temporary):
        # Stop 后的核验到期仍是同一个未知状态，不打断其他轮次的完成提示。
        if self.state == "unknown" and self.hide_at is not None:
            return None
        self.state = "unknown"
        self.hide_at = now + UNKNOWN_ROW_MS if temporary else None
        return self if self.admitted else None

    def row(self, now):
        last = self.end if self.end is not None else now
        elapsed = None if self.start is None else (last - self.start) // 1000
        quiet = None if self.last_ms is None else (now - self.last_ms) // 1000
        reasons = []
        if any(k.startswith("input:") or k in ("question", "waitingOnUserInput") for k in self.pending):
            reasons.append("回答")
        if "waitingOnApproval" in self.pending or "approval" in self.pending:
            reasons.append("审批")
        if self.degraded and self.state == "unknown":
            reasons.append("核验中断")
        if self.resumed:
            reasons.append("接续")
        return TaskRow(f"T{self.number}", self.project, self.state, elapsed, quiet,
                       "+".join(reasons), self.conversation)

    def clear_questions(self):
        for request in list(self.pending):
            if request.startswith("input:"):
                del self.pending[request]

    def accept(self, event: Event) -> bool:
        if event.event_id and event.event_id in self.events:
            return False
        if event.seq is not None:
            if event.seq <= self.seq:
                return False
            self.seq = event.seq
        if event.event_id:
            self.events.add(event.event_id)
        return True

    def rank(self, now: int, hold=HOLD_MS) -> tuple[int, int, int] | None:
        if not self.admitted:
            return None
        match self.state:
            case "waiting":
                return 0, min(self.pending.values()), self.number
            case "failed" if not self.seen:
                return 1, self.end, self.number
            case "running":
                return 2, self.start if self.start is not None else now, self.number
            case "completed" | "stopped" if now - self.end < hold[self.state]:
                return 3, -self.end, self.number
            case "unknown" if self.hide_at is None or now < self.hide_at:
                return 4, 0, self.number
        return None


class Tasks:
    """每个实例只接受一个选定来源，避免无法关联的来源重复计数。"""

    def __init__(self, source: str = "demo", *, known_idle: bool = False,
                 recover: bool = False, verify: bool = False):
        self.source = source
        self.hold = HOLD_MS.copy()
        self.recover = recover
        self.verify = verify and source == "hooks"
        self.conversations = {}
        # 休息是本机已观察任务的展示状态，不推断其他窗口是否空闲。
        self.can_rest = known_idle
        self.turns: dict[tuple[str, str, str], _Turn] = {}
        self.now = 0
        self.notices = 0
        self.front: _Turn | None = None
        self.batch = Batch()

    def update(self, now: int, event: Event = Event("tick")) -> Task:
        if now < self.now:
            raise ValueError("单调时间不能倒退")
        self.now = now
        result = None
        lost = False
        if event.source == self.source and not event.child:
            lost = event.kind == "lost"
            result = self._apply(now, event)

        active = set()
        waiting = 0
        best = None
        front = None
        for turn in self.turns.values():
            if not turn.admitted:
                continue
            if turn.state in ("running", "waiting"):
                active.add(turn.number)
            waiting += turn.state == "waiting"
            # 结果只在首次产生或连续占据前台时可见，抢占后不补播。
            if turn.state in HOLD_MS and turn is not result:
                if turn is not self.front or lost or (result and result.state == "unknown"):
                    continue
            rank = turn.rank(now, self.hold)
            if rank is not None and (best is None or rank < best):
                best, front = rank, turn

        if self.front is not None and self.front is not front:
            self.front.notice = None
        self.front = front
        completed = self.batch.sync(active, result, clear=front is None)
        if front is None:
            return Task("idle" if self.can_rest else "unknown", completed=completed)
        if front is result and front.state in HOLD_MS:
            self.notices += 1
            front.notice = f"N{self.notices}"
        row = front.row(now)
        return Task(row.state, row.id, len(active), waiting, row.elapsed_s, front.notice,
                    row.project, completed)

    def invalidate_unverified_work(self):
        """休眠后未启用核验时，不把旧运行记录当成仍在工作。问答须有解除证据。"""
        for turn in self.turns.values():
            if turn.state == "running" and not turn.pending:
                turn.state, turn.hide_at = "unknown", self.now

    def rows(self):
        """仅公开当前仍需展示的任务，不暴露会话或请求键。"""
        visible = [t for t in self.turns.values() if t is self.front
                   or (t.rank(self.now, self.hold) is not None and t.state not in HOLD_MS and t.end is None)
                   or (t.state == "failed" and not t.seen)]
        return [t.row(self.now) for t in sorted(visible, key=lambda t: t.rank(self.now, self.hold))]

    def completed_rows(self):
        results = (t for t in self.turns.values() if t.number in self.batch.finished)
        return [t.row(self.now) for t in sorted(results, key=lambda t: (t.end, t.number), reverse=True)]

    def recent_completion(self):
        """仅供 Mac 对照，按实际完成时间选取，本身不参与主显示或提醒。"""
        results = (t for t in self.turns.values() if t.number in self.batch.finished
                   and self.now - t.end < self.hold["completed"])
        latest = max(results, key=lambda t: (t.end, t.number), default=None)
        return latest.row(self.now) if latest and latest is not self.front else None

    def dismiss(self, number: str) -> Event | None:
        """仅移除本次观察中的指定行。保留编号和结束标记，拒绝迟到消息。"""
        for (source, session, key), turn in self.turns.items():
            if f"T{turn.number}" != number:
                continue
            if turn.rank(self.now, self.hold) is None or turn.state in HOLD_MS:
                return None
            turn.retire(self.now)
            return Event("dismiss", key, session=session, source=source)
        return None

    def closed(self, event: Event) -> bool:
        turn = self.turns.get((event.source, event.session, event.turn))
        return turn is not None and turn.end is not None

    def _apply(self, now: int, event: Event) -> _Turn | None:
        kind = event.kind
        if kind in ("lost", "idle"):
            self.can_rest = kind == "idle"
            for turn in self.turns.values():
                if turn.end is None:
                    turn.pending.clear()
                    turn.state = "unknown"
                if self.can_rest and turn.state == "unknown":
                    turn.state, turn.end = "idle", now
            return None
        hook_only = self.source == "hooks" and kind in (
            "question", "question_end", "attempt", "check_degraded", "check_active",
            "check_pending", "excluded", "superseded"
        )
        if not event.turn or (not hook_only and kind not in TURN_EVENTS):
            return None
        key = (event.source, event.session, event.turn)
        if hook_only and key not in self.turns and not (self.recover and kind == "attempt"):
            return None
        if kind in ("question", "question_end") and not event.request:
            return None
        if key not in self.turns:
            if kind in ("resolve", "seen", "permission", "tool_error", "uncertain"):
                return None
            if self.verify and kind not in ("start", "attempt"):
                return None
            conversation = ""
            if self.source == "hooks":
                conversation = self.conversations.setdefault(
                    event.session, f"C{len(self.conversations) + 1}")
            self.turns[key] = _Turn(len(self.turns) + 1, admitted=not self.verify,
                                    conversation=conversation)
        turn = self.turns[key]
        if not turn.accept(event):
            return None
        if kind == "seen" and turn.state == "failed":
            turn.seen = True
        if turn.end is not None:
            # 不同的主轮次终态相互矛盾。保留原结束时间，不复活或追加提醒。
            if turn.state in TERMINAL and kind in TERMINAL and kind != turn.state:
                turn.state, turn.notice = "unknown", None
                return turn
            return None

        if kind in ("excluded", "superseded"):
            turn.retire(now)
            return None
        if self.verify and kind in ("check_pending", "check_active", "completed", "failed"):
            # 只有精确匹配本会话最新轮次才能替换旧轮次。其他项目或同项目的
            # 不同会话互不影响，尚未核实的新提交也不能被旧轮次的轮询覆盖。
            turn.admitted = True
            if event.latest:
                for (_, session, _), previous in self.turns.items():
                    if (session == event.session and previous is not turn
                            and previous.admitted and previous.end is None):
                        previous.retire(now)
        if kind == "check_pending":
            return None
        if kind == "check_degraded":
            if not turn.admitted:
                # 服务慢于 Hook 时仍保留候选的原始状态，待精确命中后再展示。
                return None
            # 核验通道掉线不等于独立的 Hook 问答已解除。
            for flag in ("waitingOnApproval", "waitingOnUserInput"):
                turn.pending.pop(flag, None)
            turn.degraded = True
            if not turn.pending:
                return turn.unknown(now, temporary=True)
            return None
        if kind == "check_active":
            if turn.degraded and not turn.pending:
                turn.state = "running"
            turn.degraded = False
            return None
        if kind in ("start", "attempt", "permission", "question", "question_end", "Stop", "stop"):
            turn.last_ms = now
            turn.degraded = False
        match kind:
            case "attempt":
                # 模型请求可在卡片打开时继续，不能视作用户输入。
                if self.recover and turn.start is None:
                    turn.start, turn.project, turn.resumed = now, event.project, True
                if not turn.pending:
                    turn.state = "running"
            case "question":
                if "question_end:" + event.request not in turn.events:
                    turn.pending.setdefault("input:" + event.request, now)
                    turn.state = "waiting"
            case "question_end":
                request = "input:" + event.request
                if request in turn.pending:
                    since = turn.pending.pop(request)
                    if now - since < QUICK_RETURN_MS:
                        turn.pending["input:sent:" + event.request] = since
                    elif not turn.pending:
                        turn.state = "running"
            case "start":
                if turn.start is None:
                    turn.start = now
                    turn.project = event.project
                elif self.source == "hooks":
                    # 同轮 UserPromptSubmit 无调用号，只解除最早一项已发出的异步问答。
                    sent = (k for k in turn.pending if k.startswith("input:sent:"))
                    first = min(sent, key=turn.pending.get, default=None)
                    if first is not None:
                        del turn.pending[first]
                if not turn.pending:
                    turn.state = "running"
            case "wait" if event.request:
                if event.request not in turn.pending:
                    turn.last_ms = now
                turn.pending.setdefault(event.request, now)
                turn.state = "waiting"
            case "resolve" if event.request in turn.pending:
                turn.last_ms = now
                del turn.pending[event.request]
                if self.source == "hooks" and event.request == "waitingOnUserInput":
                    turn.clear_questions()
                if not turn.pending:
                    turn.state = "running"
            case "uncertain":
                turn.pending.clear()
                return turn.unknown(now, temporary=self.source == "hooks")
            case "Stop" | "stop":
                # Stop 可能继续执行，后续确证仍可更新本轮。
                if self.source == "hooks":
                    turn.clear_questions()
                if not turn.pending:
                    return turn.unknown(now, temporary=self.source == "hooks")
            case "completed" | "failed" | "stopped" | "interrupted":
                if not turn.admitted:
                    turn.retire(now)
                    return None
                turn.pending.clear()
                turn.state = "unknown" if kind == "interrupted" else kind
                if kind in HOLD_MS:
                    self.can_rest = True
                turn.end = max(turn.start or 0, now - max(0, event.age_ms))
                turn.last_ms = turn.end
                turn.degraded = False
                return turn
        return None

    def next_expiry(self) -> int | None:
        """前台结果的下一次切换时刻，避免心跳推迟结果消失。"""
        if self.front and self.front.state in HOLD_MS:
            return self.front.end + self.hold[self.front.state]
        return None
