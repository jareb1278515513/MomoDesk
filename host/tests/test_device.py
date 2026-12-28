import json

import pytest

from momodesk.device import VirtualDevice
from momodesk.protocol import encode
from momodesk.transport import serial


@pytest.mark.parametrize("transport", ["memory", "pty"])
def test_virtual_serial(samples, transport):
    a, b = samples
    receiver = VirtualDevice()
    with serial(transport, receiver) as link:
        link.write(encode(a) + encode(b), 100)
        assert receiver.frame == b and receiver.frame is not b
        assert receiver.plays == 1
        link.write(encode(dict(b, seq=19, pet="cat")), 2100)
        assert receiver.plays == 1 and receiver.effect == (100, 2700)
        link.write(encode(dict(a, seq=20)), 2200)
        assert receiver.effect is None and receiver.state == "waiting"
        link.write(encode(dict(b, seq=21)), 2300)
        assert receiver.plays == 1 and receiver.accepted == 5


def test_byte_stream_and_overflow(samples):
    a, b = samples
    receiver = VirtualDevice()
    data = json.dumps(dict(a, extra="橘猫"), ensure_ascii=False).encode()
    for byte in data.ljust(1024) + b"\r":
        receiver.feed(bytes([byte]), 0)
        assert receiver.frame is None
    receiver.feed(b"\n", 0)
    assert receiver.frame == a
    receiver.feed(b"\xff\nboot\n" + b"x" * 100000, 1)
    assert len(receiver.buffer) <= 1025
    receiver.feed(encode(b), 2)
    assert receiver.frame == a
    receiver.feed(b"{}\n" + encode(b), 3)
    assert receiver.frame == b and receiver.accepted == 2


@pytest.mark.parametrize("start", [0, 2**32 - 1000])
def test_watchdog_and_recovery(samples, start):
    a, b = samples
    receiver = VirtualDevice(start)
    assert receiver.state == "connecting"
    receiver.feed(encode(a), start)
    receiver.feed(encode(a) + b"invalid\n" + encode(b).replace(b'"v":1', b'"v":2'),
                  (start + 9999) % 2**32)
    assert receiver.frame == a
    receiver.tick((start + 10000) % 2**32)
    assert receiver.state == "offline" and receiver.frame is receiver.effect is None
    receiver.feed(encode(a), (start + 10001) % 2**32)
    assert receiver.state == "offline"
    receiver.feed(encode(dict(b, seq=30)), (start + 10002) % 2**32)
    assert receiver.state == "completed" and receiver.plays == 0
    receiver.feed(encode(dict(b, seq=31)), (start + 10003) % 2**32)
    assert receiver.plays == 0


def test_initial_sync_retired_session_and_partial_reconnect(samples):
    a, b = samples
    receiver = VirtualDevice()
    receiver.tick(10000)
    assert receiver.state == "offline"
    receiver.feed(encode(b), 10001)
    assert receiver.plays == 0
    receiver.feed(encode(a)[:100], 10002)
    receiver.reset_stream()
    fresh = dict(b, sid="000000ab", seq=3)
    receiver.feed(encode(fresh) + encode(dict(a, seq=99)), 10003)
    assert receiver.frame == fresh and receiver.plays == 0
    receiver.feed(encode(dict(fresh, seq=4, task=dict(b["task"], notice="N10"))), 10004)
    assert receiver.plays == 1
    receiver.tick(12704)
    assert receiver.effect is None
