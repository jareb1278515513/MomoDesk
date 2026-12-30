"""每个本机用户一个受限的非阻塞事件入口。"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import re
import socket
import stat

from .hook import KINDS, PROJECT, endpoint, private
from .state import Event


@contextmanager
def listen(path=None, *, verify=False, recover=False):
    if recover and not verify:
        raise ValueError("接续需要核验")
    path = path or endpoint()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not private(path.parent):
        raise PermissionError("事件目录权限不安全")
    with path.with_suffix(".lock").open("a") as lock, socket.socket(
        socket.AF_UNIX, socket.SOCK_DGRAM
    ) as sock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        alternate = path.with_suffix(".recover" if recover else ".verify")
        for target in (path, path.with_suffix(".verify"), path.with_suffix(".recover")):
            if target.is_socket() and stat.S_ISSOCK(target.lstat().st_mode):
                target.unlink()
        if verify:
            path = alternate
        sock.bind(str(path))
        try:
            os.chmod(path, 0o600)
            sock.setblocking(False)
            yield sock
        finally:
            path.unlink(missing_ok=True)


def receive(sock, register=None, *, recover=False):
    try:
        row = json.loads(sock.recv(513))
    except (ValueError, RecursionError):
        return None
    if not isinstance(row, list) or len(row) not in (3, 4, 5) or row[0] not in KINDS.values():
        return None
    kind, session, turn = row[:3]
    project = None
    attach = kind == "start" or (recover and kind == "attempt")
    if attach and isinstance(row[-1], dict):
        extra = row.pop()
        project = extra.get("project")
        if len(extra) != 1 or not isinstance(project, str) or not PROJECT.fullmatch(project):
            return None
    if len(row) not in (3, 4) or (recover and kind == "attempt" and len(row) != 4):
        return None
    if not all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v)
               for v in (session, turn)):
        return None
    if kind in ("question", "question_end"):
        if len(row) != 4 or not isinstance(row[3], str) or not re.fullmatch("[a-f0-9]{64}", row[3]):
            return None
        # 问答关联号已经在 Hook 中取摘要，绝不能作为会话查询键传给核验器。
        return Event(kind, turn, request=row[3], session=session, source="hooks",
                     event_id=kind + ":" + row[3])
    event = Event(kind, turn, session=session, source="hooks", project=project)
    if len(row) == 4:
        key = row[3]
        if (register is None or not attach or not isinstance(key, str)
                or not re.fullmatch("[a-zA-Z0-9_-]{1,256}", key)
                or hashlib.sha256(key.encode()).hexdigest() != session):
            return None
        register(event, key)
    return event
