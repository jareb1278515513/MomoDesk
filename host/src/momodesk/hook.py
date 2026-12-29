"""独立只读 Hook。用 python -I -S 启动，助手不在线也始终放行。"""
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import sys

KINDS = {"UserPromptSubmit": "start", "Stop": "Stop", "Interrupt": "stopped",
         "PermissionRequest": "permission", "PreModelRequest": "attempt",
         "PreToolUse": "question", "PostToolUse": "question_end"}
QUESTION_TOOLS = ("request_user_input", "request_user_input_async")
MAX_INPUT = 1024 * 1024


def endpoint():
    return Path.home() / "Library/Application Support/MomoDesk/events.sock"


def private(directory):
    info = directory.lstat()
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077)


def redact(row):
    if not isinstance(row, dict) or row.get("agent_id") or row.get("agent_type"):
        return None
    name = row.get("hook_event_name")
    if not isinstance(name, str) or name not in KINDS:
        return None
    ids = [row.get("session_id"), row.get("turn_id")]
    if name in ("PreToolUse", "PostToolUse"):
        if row.get("tool_name") not in QUESTION_TOOLS:
            return None
        ids.append(row.get("tool_use_id"))
    if not all(isinstance(v, str) and 0 < len(v) <= 256 for v in ids):
        return None
    return [KINDS[name], *(hashlib.sha256(v.encode()).hexdigest() for v in ids)]


def forward(raw, path):
    if len(raw) > MAX_INPUT or not private(path.parent):
        return
    row = json.loads(raw)
    event = redact(row)
    if event:
        # 普通入口永远只收摘要。仅显式核验入口可以收到新主轮次的查询键。
        alternate = path.with_suffix(".verify")
        if not path.exists() and alternate.is_socket():
            info = alternate.lstat()
            if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077):
                return
            path = alternate
            if event[0] == "start":
                event.append(row["session_id"])
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.sendto(json.dumps(event).encode(), str(path))


if __name__ == "__main__":
    try:
        forward(sys.stdin.buffer.read(MAX_INPUT + 1), endpoint())
    except Exception:
        # 不向 Codex 返回错误、原始输入、指令或审批决定。
        pass
