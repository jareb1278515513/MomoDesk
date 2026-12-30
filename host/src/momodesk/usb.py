"""显式选择串口，重连时核对 USB 身份，只发送最新快照。"""

import time
from datetime import datetime

import serial
from serial.tools import list_ports

from .protocol import Session

BRIDGE = (0x1A86, 0x55D3)


def candidates():
    return {p.device: (p.vid, p.pid, p.serial_number) for p in list_ports.comports()
            if (p.vid, p.pid) == BRIDGE and p.device.startswith("/dev/cu.")}


def _open(path):
    port = serial.Serial(port=None, baudrate=115200, timeout=0, write_timeout=0,
                         exclusive=True)
    port.port = path
    port.dtr = port.rts = False
    port.open()
    return port


class Usb:
    def __init__(self, path, scan=candidates, opener=_open):
        self.path, self.scan, self.opener = path, scan, opener
        self.identity = scan().get(path)
        if not self.identity or not self.identity[2]:
            raise ValueError("请选择 ports 列出的带序列号的目标设备")
        self.port = None
        self.retry = 0
        self.delay = 1
        self.sent = 0
        self.quiet = False
        self.muted = None
        self.last = None

    def close(self):
        if self.port:
            self.port.close()
            self.port = None

    def send(self, snapshot, now):
        if now < self.retry:
            return
        try:
            if self.scan().get(self.path) != self.identity:
                raise OSError
            if self.port is None:
                self.port = self.opener(self.path)
                self.session = Session()
                self.muted = snapshot["task"]["notice"]
                self.last = None
            if snapshot == self.last and now < self.heartbeat:
                return
            value = snapshot
            if self.muted and self.muted == snapshot["task"]["notice"]:
                value = dict(snapshot, task=dict(snapshot["task"], notice=None))
            packet = self.session.packet(value)
            if self.port.write(packet) != len(packet):
                raise OSError
        except OSError:
            self.close()
            if not self.quiet:
                print(f"串口占用、断开或身份不符，{self.delay} 秒后重试", flush=True)
            self.retry = now + self.delay
            self.delay = min(15, self.delay * 2)
            return
        self.last = snapshot
        self.heartbeat = now + 2
        self.delay = 1
        self.sent += 1
        if not self.quiet:
            print(f"已发送 seq={self.session.seq} {value['pet']} {value['page']} "
                  f"{value['task']['state']} 亮度={value['brightness']}%", flush=True)


def slideshow(pet, seconds, brightness, page):
    """实机验收场景。每轮 36 秒，末尾留出 12 秒停发观察失联。"""
    cycle, pos = divmod(seconds, 36)
    index = pos // 3
    if index >= 8:
        return None
    state = ("idle", "running", "waiting", "running", "failed",
             "completed", "stopped", "unknown")[index]
    if cycle % 2:
        pet = "neon" if pet == "cat" else "cat"
    if page == "cycle":
        page = ("performance", "unread", "codex")[pos] if index == 0 else "codex"
    if state in ("waiting", "failed"):
        page = "codex"
    return {
        "mode": "demo", "clock": datetime.now().strftime("%H:%M"),
        "pet": pet, "page": page, "brightness": brightness,
        "task": {"state": state, "id": None if state in ("idle", "unknown") else "T1",
                 "active": int(state in ("running", "waiting")),
                 "waiting": int(state == "waiting"),
                 "elapsed_s": pos if state in ("running", "waiting") else 15,
                 "notice": f"N{cycle * 10 + index}" if index in (5, 6) else None},
        "metrics": {"cpu": 32, "ram": 68, "battery": 86},
        "apps": {"wechat": 103, "mail": None, "messages": 0},
    }


def show(args):
    link = Usb(args.port)
    start = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            elapsed = int(now - start)
            if elapsed >= args.seconds:
                break
            frame = slideshow(args.pet, elapsed, args.brightness, args.page)
            if frame:
                link.send(frame, now)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
    return 0 if link.sent else 1
