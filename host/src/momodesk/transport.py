"""内存分片及 POSIX 伪终端。只向本进程创建的通道写入数据。"""

import os
import select
import tty
from contextlib import contextmanager


class MemorySerial:
    def __init__(self, device):
        self.device = device

    def write(self, data: bytes, now: int):
        for pos in range(0, len(data), 37):
            self.device.feed(data[pos:pos + 37], now)


class PtySerial:
    def __init__(self, device, master, slave):
        self.device = device
        self.master = master
        self.slave = slave

    def write(self, data: bytes, now: int):
        # 每次只写小块，读完再写，避免伪终端缓冲区满时自锁。
        while data:
            pending = os.write(self.master, data[:256])
            if not pending:
                raise OSError("虚拟串口写入失败")
            data = data[pending:]
            while pending:
                if not select.select([self.slave], [], [], 1)[0]:
                    raise OSError("虚拟串口读取超时")
                chunk = os.read(self.slave, min(pending, 64))
                if not chunk:
                    raise OSError("虚拟串口已关闭")
                self.device.feed(chunk, now)
                pending -= len(chunk)


@contextmanager
def serial(name, device):
    if name == "memory":
        yield MemorySerial(device)
    elif name == "pty":
        master, slave = os.openpty()
        try:
            tty.setraw(slave)
            yield PtySerial(device, master, slave)
        finally:
            os.close(slave)
            os.close(master)
    else:
        raise ValueError("不支持的虚拟串口")
