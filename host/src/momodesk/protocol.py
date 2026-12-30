"""v1 完整快照。收发两端使用相同字段约束，额外字段一律丢弃。"""

import json
import re
import secrets

from .hook import PROJECT

MAX_BODY = 1024
MAX_SEQ = 2**32 - 1
MAX_VALUE = 2**31 - 1
PAGES = ("codex", "performance", "unread")
PETS = ("cat", "neon")
STATES = ("running", "waiting", "failed", "completed", "stopped", "idle", "unknown")


class InvalidFrame(ValueError):
    def __init__(self):
        super().__init__("无效的 v1 快照")


def _require(valid):
    if not valid:
        raise InvalidFrame()


def _integer(low=0, high=MAX_VALUE):
    return lambda x: type(x) is int and low <= x <= high


def _matches(pattern):
    return lambda x: isinstance(x, str) and re.fullmatch(pattern, x) is not None


def _optional(check):
    return lambda x: x is None or check(x)


_FIELDS = {
    "v": _integer(1, 1),
    "type": lambda x: x == "snapshot",
    "sid": _matches("[0-9a-f]{8}"),
    "seq": _integer(1, MAX_SEQ),
    "clock": _matches("([01][0-9]|2[0-3]):[0-5][0-9]"),
    "mode": ("live", "demo").__contains__,
    "pet": PETS.__contains__,
    "page": PAGES.__contains__,
    "brightness": _integer(10, 100),
    "task": {
        "state": STATES.__contains__,
        "id": _optional(_matches("T[0-9]{1,6}")),
        "active": _integer(0, 65535),
        "waiting": _integer(0, 65535),
        "elapsed_s": _optional(_integer()),
        "notice": _optional(_matches("N[0-9]{1,10}")),
    },
    "metrics": {k: _optional(_integer(0, 100)) for k in ("cpu", "ram", "battery")},
    "apps": {k: _optional(_integer()) for k in ("wechat", "mail", "messages")},
}


def _project(value, fields):
    _require(isinstance(value, dict))
    result = {}
    for key, check in fields.items():
        _require(key in value)
        item = value[key]
        if isinstance(check, dict):
            result[key] = _project(item, check)
        else:
            _require(check(item))
            result[key] = item
    return result


def validate(value: object) -> dict:
    frame = _project(value, _FIELDS)
    if "light" in value:
        _require(type(value["light"]) is bool)
        frame["light"] = value["light"]
    source, metrics = value["metrics"], frame["metrics"]
    if "power" in source:
        power = source["power"]
        _require(power is None or (metrics["battery"] is not None and
                                   power in ("charging", "ac", "battery")))
        metrics["power"] = power
    if "ram_used_mib" in source or "ram_total_mib" in source:
        used, total = source.get("ram_used_mib"), source.get("ram_total_mib")
        _require(metrics["ram"] is not None and _integer(1, 2**24)(total) and _integer(0, total)(used))
        metrics.update(ram_used_mib=used, ram_total_mib=total)
    if "cpu_history" in source:
        history = source["cpu_history"]
        _require(isinstance(history, list) and 1 <= len(history) <= 30 and
                 all(_optional(_integer(0, 100))(v) for v in history) and history[-1] == metrics["cpu"])
        metrics["cpu_history"] = history
    task = frame["task"]
    if "completed" in value["task"]:
        count = value["task"]["completed"]
        _require(_integer(0, 65535)(count))
        task["completed"] = count
    project = value["task"].get("project")
    if project is not None:
        _require(task["id"] is not None and isinstance(project, str) and PROJECT.fullmatch(project))
        task["project"] = project
    state = task["state"]
    _require(task["id"] is not None or state in ("idle", "unknown"))
    _require(task["waiting"] <= task["active"])
    _require((task["waiting"] > 0) == (state == "waiting"))
    _require(task["notice"] is None or state in ("completed", "stopped"))
    return frame


def encode(frame: dict) -> bytes:
    body = json.dumps(validate(frame), separators=(",", ":")).encode("utf-8")
    _require(len(body) <= MAX_BODY)
    return body + b"\n"


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _invalid_constant(_):
    raise InvalidFrame()


def decode(line: bytes) -> dict:
    """解析一行，可含 LF 或 CRLF。错误信息不拼接原始输入。"""
    if line.endswith(b"\n"):
        line = line[:-1].removesuffix(b"\r")
    _require(len(line) <= MAX_BODY and b"\n" not in line)
    try:
        value = json.loads(line.decode("utf-8"), object_pairs_hook=_unique,
                           parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        pass
    else:
        return validate(value)
    raise InvalidFrame()


class Session:
    """一次主机发送会话，序号跳跃无需补发。"""

    def __init__(self):
        self.sid = secrets.token_hex(4)
        self.seq = 0

    def packet(self, snapshot: dict) -> bytes:
        if self.seq == MAX_SEQ:
            self.sid = secrets.token_hex(4)
            self.seq = 0
        self.seq += 1
        return encode(dict(snapshot, v=1, type="snapshot", sid=self.sid, seq=self.seq))
