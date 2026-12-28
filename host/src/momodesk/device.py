"""虚拟设备只接收字节。时钟与 ESP32 一样使用无符号 32 位毫秒。"""

from .protocol import MAX_BODY, InvalidFrame, decode

TIMEOUT = 10_000


class VirtualDevice:
    def __init__(self, boot_ms=0):
        self.last_ms = boot_ms
        self.frame = None
        self.state = "connecting"
        self.sid = None
        self.seq = 0
        self.retired = set()
        self.seen = set()
        self.plays = 0
        self.effect = None
        self.accepted = 0
        self.reset_stream()

    def reset_stream(self):
        """重接时不拼接两条线上的残片，也不延长在线时间。"""
        self.buffer = bytearray()
        self.dropping = False
        self.syncing = True

    def tick(self, now: int):
        if (now - self.last_ms) % 2**32 >= TIMEOUT:
            self.frame = None
            self.effect = None
            self.state = "offline"
            self.syncing = True
        if self.effect:
            start, duration = self.effect
            if (now - start) % 2**32 >= duration:
                self.effect = None

    def feed(self, chunk: bytes, now: int):
        self.tick(now)
        for byte in chunk:
            if byte == 10:
                if not self.dropping:
                    try:
                        frame = decode(bytes(self.buffer) + b"\n")
                    except InvalidFrame:
                        pass
                    else:
                        self._accept(frame, now)
                self.buffer.clear()
                self.dropping = False
            elif not self.dropping:
                if len(self.buffer) < MAX_BODY or (len(self.buffer) == MAX_BODY and byte == 13):
                    self.buffer.append(byte)
                else:
                    self.buffer.clear()
                    self.dropping = True

    def _accept(self, frame, now):
        sid = frame["sid"]
        if sid in self.retired or (sid == self.sid and frame["seq"] <= self.seq):
            return
        if sid != self.sid:
            if self.sid is not None:
                self.retired.add(self.sid)
            self.sid = sid
            self.seen.clear()
            self.syncing = True

        task = frame["task"]
        notice = task["notice"]
        if self.syncing or self.state != task["state"] or notice != self.frame["task"]["notice"]:
            self.effect = None
        if notice is not None and notice not in self.seen:
            self.seen.add(notice)
            if not self.syncing:
                self.plays += 1
                self.effect = (now, 2700 if task["state"] == "completed" else 600)
        self.syncing = False
        self.seq = frame["seq"]
        self.frame = frame
        self.state = task["state"]
        self.last_ms = now
        self.accepted += 1
