"""菜单栏与命令行共用的本机偏好。只保存显式选择，不保存当前任务和临时页面。"""
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .hook import endpoint, private
from .protocol import PETS
from .usb import BRIDGE

PREFERENCES = endpoint().parent / "preferences.json"
MODES = {"auto": "智能模式", "codex": "桌宠模式", "performance": "性能模式", "unread": "应用角标"}
HOLDS = (15, 30, 60, 120, 300, 600)
INTERVALS = (5, 10, 15, 30, 60)


@dataclass(frozen=True)
class Preferences:
    pet: str = "cat"
    page: str = "auto"
    brightness: int = 90
    light: bool = True
    hold: int = 120
    interval: int = 10
    port: str = ""
    serial: str = ""
    verify: bool = False
    badges: bool = False

    def __post_init__(self):
        if (self.pet not in PETS or self.page not in tuple(MODES)
                or (self.page == "unread" and not self.badges)
                or type(self.brightness) is not int or not 10 <= self.brightness <= 100
                or type(self.hold) is not int or self.hold not in HOLDS
                or type(self.interval) is not int or self.interval not in INTERVALS
                or any(type(b) is not bool for b in (self.light, self.verify, self.badges))
                or not isinstance(self.port, str) or not isinstance(self.serial, str)
                or bool(self.port) != bool(self.serial)
                or (self.port and not re.fullmatch(r"/dev/cu\.[a-zA-Z0-9_.-]{1,100}", self.port))
                or len(self.serial) > 128 or not all(c.isprintable() for c in self.serial)):
            raise ValueError("偏好设置无效")

    def choose(self, path, devices):
        if not path:
            return replace(self, port="", serial="")
        identity = devices.get(path)
        if not identity or identity[:2] != BRIDGE or not identity[2]:
            raise ValueError("设备已断开或缺少 USB 身份")
        return replace(self, port=path, serial=identity[2])

    def locate(self, devices):
        if not self.serial:
            return None
        matches = [path for path, info in devices.items() if info == (*BRIDGE, self.serial)]
        return matches[0] if len(matches) == 1 else None


def load(path=None):
    path = path or PREFERENCES
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
            return Preferences()
        return Preferences(**json.loads(path.read_bytes()))
    except (OSError, ValueError, TypeError, RecursionError):
        return Preferences()


def save(value, path=None):
    path = path or PREFERENCES
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    if not private(path.parent) or path.is_symlink():
        raise PermissionError("偏好目录或文件不可用")
    content = json.dumps(asdict(value), ensure_ascii=False, indent=2) + "\n"
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        try:
            temp.write(content)
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
