"""每个本机用户一个受限的非阻塞事件入口。"""
from contextlib import contextmanager
import fcntl
import json
import os
import re
import socket
import stat

from .hook import KINDS, endpoint, private
from .state import Event


@contextmanager
def listen(path=None):
    path = path or endpoint()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not private(path.parent):
        raise PermissionError("事件目录权限不安全")
    with path.with_suffix(".lock").open("a") as lock, socket.socket(
        socket.AF_UNIX, socket.SOCK_DGRAM
    ) as sock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.is_socket() and stat.S_ISSOCK(path.lstat().st_mode):
            path.unlink()
        sock.bind(str(path))
        try:
            os.chmod(path, 0o600)
            sock.setblocking(False)
            yield sock
        finally:
            path.unlink(missing_ok=True)


def receive(sock):
    try:
        row = json.loads(sock.recv(512))
    except (ValueError, RecursionError):
        return None
    if not isinstance(row, list) or len(row) != 3 or row[0] not in KINDS.values():
        return None
    kind, session, turn = row
    if not all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v)
               for v in (session, turn)):
        return None
    return Event(kind, turn, session=session, source="hooks")
