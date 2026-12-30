"""只读查询现有本机 App Server。绝不恢复线程或答复服务端请求。"""
import json
import os
from pathlib import Path
import time

from websockets.sync.client import unix_connect

from .state import Event


class Unavailable(Exception):
    """数据源不完整或不可用，不携带服务端原文。"""


def control_path():
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return root / "app-server-control" / "app-server-control.sock"


class Metadata:
    def __init__(self, conn):
        self.conn = conn
        self.seq = 0
        self.call("initialize", {"clientInfo": {"name": "momodesk", "version": "0.1.0"}})
        self.conn.send('{"method":"initialized"}')

    def call(self, method, params):
        if method not in ("initialize", "hooks/list", "thread/loaded/list", "thread/read", "thread/turns/list"):
            raise Unavailable
        self.seq += 1
        self.conn.send(json.dumps({"method": method, "id": self.seq, "params": params}))
        end = time.monotonic() + 2
        while time.monotonic() < end:
            row = json.loads(self.conn.recv(timeout=max(0, end-time.monotonic())))
            if "method" not in row and row.get("id") == self.seq:
                if not isinstance(row.get("result"), dict):
                    raise Unavailable
                return row["result"]
        raise Unavailable

    def loaded(self):
        result = self.call("thread/loaded/list", {"limit": 64})
        ids = result.get("data")
        if (result.get("nextCursor") or not isinstance(ids, list)
                or not all(isinstance(i, str) and i for i in ids)):
            raise Unavailable
        return ids

    def _primary_status(self, key):
        thread = self.call("thread/read", {"threadId": key, "includeTurns": False})["thread"]
        if thread["id"] != key or thread.get("turns"):
            raise Unavailable
        if (thread.get("parentThreadId") or thread.get("agentRole") or
                thread.get("source") not in ("cli", "exec", "vscode", "appServer")):
            return None
        return thread["status"]

    def primary(self, key):
        # 桌面主对话可为 notLoaded。只用归属字段判定，绝不恢复或加载对话。
        return self._primary_status(key) is not None

    def status(self, key):
        status = self._primary_status(key)
        if status is None:
            return None
        if status["type"] == "idle":
            return "idle", set()
        if status["type"] != "active":
            raise Unavailable
        flags = set(status["activeFlags"])
        if flags - {"waitingOnApproval", "waitingOnUserInput"}:
            raise Unavailable
        return "active", flags

    def latest(self, key):
        result = self.call("thread/turns/list", {
            "threadId": key, "itemsView": "notLoaded", "limit": 1, "sortDirection": "desc",
        })
        if not result["data"]:
            raise Unavailable
        turn = result["data"][0]
        if (turn.get("itemsView") != "notLoaded" or turn.get("items")
                or not isinstance(turn.get("id"), str) or not turn["id"]):
            raise Unavailable
        return turn["id"], turn["status"]


def connect():
    path = control_path()
    if not path.is_socket() or path.stat().st_uid != os.getuid():
        raise Unavailable
    return unix_connect(str(path), proxy=None, open_timeout=2, close_timeout=0.3,
                        compression=None, max_size=1024*1024)


class Monitor:
    """只匹配已亲眼观察到的活跃轮次，不将历史结果当成刚完成。"""
    def __init__(self):
        self.active = {}

    def sample(self, client):
        current, updates = {}, []
        observed = set()
        for key in client.loaded():
            status = client.status(key)
            if status is None:
                continue
            observed.add(key)
            phase, flags = status
            previous, old_flags = self.active.get(key, (None, set()))
            if phase == "idle" and previous is None:
                continue
            turn, state = client.latest(key)
            if previous and turn != previous:
                updates.append(Event("interrupted", previous, session=key, source="server"))
                old_flags = set()
            if phase == "idle":
                if turn == previous:
                    kind = state if state in ("completed", "failed") else "interrupted"
                    updates.append(Event(kind, turn, session=key, source="server"))
                continue
            if state != "inProgress":
                raise Unavailable
            current[key] = (turn, flags)
            if turn != previous:
                updates.append(Event("start", turn, session=key, source="server"))
            for kind, requests in [("wait", flags-old_flags), ("resolve", old_flags-flags)]:
                for request in sorted(requests):
                    updates.append(Event(kind, turn, request, key, source="server"))

        if not observed or self.active.keys() - observed:
            raise Unavailable
        self.active = current
        if not current and not updates:
            updates.append(Event("idle", source="server"))
        return updates


def watch(queue, stop):
    delay = 1
    while not stop.is_set():
        try:
            with connect() as connection:
                client = Metadata(connection)
                monitor = Monitor()
                while not stop.is_set():
                    for event in monitor.sample(client):
                        queue.put(event)
                    delay = 1
                    stop.wait(1)
        except Exception:
            # 断连、版本差异及无已加载线程都不能证明用户空闲。
            queue.put(Event("lost", source="server"))
            stop.wait(delay)
            delay = min(15, delay*2)


def probe():
    try:
        with connect() as connection:
            client = Metadata(connection)
            loaded = client.loaded()
            current = os.environ.get("CODEX_THREAD_ID")
            scope = "不确定"
            if current:
                scope = "已加载" if current in loaded else "未加载"
            hooks = "Hook 状态未知"
            try:
                data = client.call("hooks/list", {"cwds": [os.getcwd()]})["data"]
                selected = [hook for entry in data for hook in entry["hooks"]
                            if "/momodesk/hook.py" in hook.get("command", "")]
                trusted = sum(h["enabled"] and h["trustStatus"] == "trusted" for h in selected)
                hooks = f"MomoDesk Hooks 已信任且启用 {trusted}/{len(selected)}"
            except (KeyError, TypeError, Unavailable):
                pass
            return (f"本机 App Server 可连接 · 已加载 {len(loaded)} 个线程 · "
                    f"当前线程{scope} · 不代表全局覆盖 · {hooks}")
    except Exception:
        return "本机 App Server 不可用或覆盖不完整 · unknown"
