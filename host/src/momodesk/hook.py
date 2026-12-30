"""独立只读 Hook。用 python -I -S 启动，助手不在线也始终放行。"""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import sys

KINDS = {"UserPromptSubmit": "start", "Stop": "Stop", "Interrupt": "stopped",
         "PermissionRequest": "permission", "PreModelRequest": "attempt",
         "PreToolUse": "question", "PostToolUse": "question_end"}
QUESTION_TOOLS = ("request_user_input", "request_user_input_async")
MAX_INPUT = 1024 * 1024
PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,11}")
CONFIG = Path(__file__).resolve().parents[2] / "projects.local.json"
MAX_CONFIG = 16384


def project_root(root):
    return Path(os.path.normpath(os.path.expanduser(root)))


def project_rules(config):
    if config.is_symlink():
        raise ValueError
    if not config.exists():
        return {"~/code/ESP32": "ESP32", "~/MyLifeOS": "MyLifeOS"}
    if not config.is_file() or config.stat().st_size > MAX_CONFIG:
        raise ValueError
    rules = json.loads(config.read_bytes())
    if not isinstance(rules, dict):
        raise ValueError
    for root, alias in rules.items():
        if (not root.startswith(("/", "~/")) or "\0" in root
                or not isinstance(alias, str) or not PROJECT.fullmatch(alias)):
            raise ValueError
    return rules


def project_alias(cwd, config=None):
    """在 Hook 内匹配目录边界，只向观察器发送预先设置的简称。"""
    if not isinstance(cwd, str) or not os.path.isabs(cwd) or "\0" in cwd:
        return None
    try:
        rules = project_rules(config or CONFIG)
        paths = {project_root(root): alias for root, alias in rules.items()}
        here = Path(os.path.normpath(cwd))
        return next((paths[p] for p in (here, *here.parents) if p in paths), None)
    except (OSError, ValueError, RecursionError):
        return None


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
        # 只有显式核验入口能接收原始查询键。项目路径不离开此进程。
        alternate = path.with_suffix(".verify")
        recover = not alternate.exists() and path.with_suffix(".recover").is_socket()
        if recover:
            alternate = path.with_suffix(".recover")
        attach = event[0] == "start"
        if not path.exists() and alternate.is_socket():
            info = alternate.lstat()
            if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077):
                return
            path = alternate
            attach = attach or (recover and event[0] == "attempt")
            if attach:
                event.append(row["session_id"])
        if attach:
            project = project_alias(row.get("cwd"))
            if project:
                event.append({"project": project})
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.sendto(json.dumps(event).encode(), str(path))


if __name__ == "__main__":
    try:
        forward(sys.stdin.buffer.read(MAX_INPUT + 1), endpoint())
    except Exception:
        # 不向 Codex 返回错误、原始输入、指令或审批决定。
        pass
