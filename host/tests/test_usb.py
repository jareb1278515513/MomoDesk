import os

import pytest

from momodesk.protocol import decode, encode
from momodesk.usb import Usb, slideshow, _open


def test_select_exclusive_pty_and_replacement():
    master, slave = os.openpty()
    path = os.ttyname(slave)
    ports = {path: (1, 2, "test")}
    link = Usb(path, lambda: ports)
    try:
        frame = slideshow("cat", 0, 10, "cycle")
        link.send(frame, 0)
        assert decode(os.read(master, 1024))["page"] == "performance"
        with pytest.raises(OSError):
            _open(path)
        ports[path] = (1, 2, "other")
        link.send(frame, 2)
        assert link.port is None and link.sent == 1
        link.send(frame, 3)
        assert link.port is None
    finally:
        link.close()
        os.close(slave)
        os.close(master)


def test_retry_latest_only_and_muted_notice():
    ports = {"test": (1, 2, "test")}
    packets = []

    class Port:
        def write(self, data):
            packets.append(decode(data))
            return len(data)

        def close(self):
            pass

    link = Usb("test", lambda: ports, lambda p: Port())
    initial = slideshow("cat", 3, 60, "cycle")
    link.send(initial, 0)
    link.send(initial, 1)
    assert len(packets) == 1
    link.send(initial, 2)
    ports.clear()
    for now, due in [(3, 4), (4, 6), (6, 10), (10, 18), (18, 33), (33, 48)]:
        link.send(initial, now)
        assert link.retry == due
    ports["test"] = (1, 2, "test")
    final = slideshow("neon", 15, 100, "cycle")
    link.send(final, 47)
    link.send(final, 48)
    assert len(packets) == 3
    assert packets[-1]["seq"] == 1 and packets[-1]["pet"] == "neon"
    assert packets[-1]["task"]["notice"] is None


def test_invalid_ports_and_scenes():
    for ports in ({}, {"test": (1, 2, None)}):
        with pytest.raises(ValueError):
            Usb("test", lambda: ports)
    for second in range(76):
        value = slideshow("cat", second, 60, "cycle")
        if second % 36 >= 24:
            assert value is None
        else:
            encode(dict(value, v=1, type="snapshot", sid="deadbeef", seq=1))
