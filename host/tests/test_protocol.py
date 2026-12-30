import json

import pytest

from momodesk.protocol import InvalidFrame, MAX_SEQ, Session, decode, encode


def test_shared_vectors(samples):
    for frame in samples:
        wire = encode(frame)
        assert wire.endswith(b"\n") and len(wire) <= 1025
        assert decode(wire) == decode(wire[:-1] + b"\r\n") == frame


@pytest.mark.parametrize("field,value", [
    ("v", 2), ("v", True), ("type", "command"), ("seq", 0), ("seq", MAX_SEQ + 1),
    ("sid", "ABCDEF12"), ("clock", "24:00"), ("clock", "09:60"), ("clock", "1:00"),
    ("mode", "test"), ("pet", []), ("page", "auto"), ("brightness", 9),
    ("brightness", 101), ("brightness", 90.0), ("brightness", "90"),
    ("task.state", "offline"), ("task.state", "running"), ("task.id", None),
    ("task.id", "T1234567"), ("task.id", "T１"), ("task.active", 0),
    ("task.active", 65536), ("task.waiting", 0), ("task.elapsed_s", -1),
    ("task.notice", "N1"), ("metrics.cpu", 101), ("metrics.ram", False),
    ("metrics.battery", 3.5), ("apps.wechat", -1), ("apps.mail", 2**31),
    ("apps.messages", {}), ("task", None),
])
def test_reject_invalid_values(samples, field, value):
    frame = samples[0]
    parent, _, key = field.rpartition(".")
    (frame[parent] if parent else frame)[key] = value
    with pytest.raises(InvalidFrame):
        encode(frame)
    with pytest.raises(InvalidFrame):
        decode(json.dumps(frame).encode())


def test_required_fields_and_extras(samples):
    frame = samples[0]
    for obj in (frame, frame["apps"], frame["task"], frame["metrics"]):
        for key in list(obj):
            value = obj.pop(key)
            with pytest.raises(InvalidFrame):
                encode(frame)
            obj[key] = value
        obj["extra"] = "private"
    assert b"private" not in encode(frame)
    assert "private" not in str(decode(json.dumps(frame).encode()))


def test_invalid_json_and_body_limit(samples):
    wire = encode(samples[0])[:-1]
    valid = wire.ljust(1024)
    assert decode(valid + b"\r\n") == samples[0]
    for bad in (valid + b" ", b"\xff", b"[]", b"{", b"{" + b'"v":1,' + wire[1:],
                wire[:-1] + b',"extra":NaN}', b"[" * 1000):
        with pytest.raises(InvalidFrame):
            decode(bad)


def test_rollover(samples, monkeypatch):
    values = iter(["aaaaaaaa", "bbbbbbbb"])
    monkeypatch.setattr("momodesk.protocol.secrets.token_hex", lambda n: next(values))
    session = Session()
    session.seq = MAX_SEQ - 1
    assert decode(session.packet(samples[0]))["seq"] == MAX_SEQ
    frame = decode(session.packet(samples[0]))
    assert (frame["sid"], frame["seq"]) == ("bbbbbbbb", 1)


def test_monitor_extensions(samples):
    frame = samples[0]
    frame["metrics"].update(power="charging", ram_used_mib=12288, ram_total_mib=16384,
                            cpu_history=[None, 0] + [32]*28)
    assert decode(encode(frame)) == frame


@pytest.mark.parametrize("extra", [
    {"power": "other"}, {"power": "ac", "battery": None}, {"power": False},
    {"ram_used_mib": 12}, {"ram_total_mib": 16}, {"ram_used_mib": 17, "ram_total_mib": 16},
    {"ram_used_mib": 1, "ram_total_mib": 0}, {"ram_used_mib": True, "ram_total_mib": 2},
    {"cpu_history": []}, {"cpu_history": [32]*31}, {"cpu_history": [True, 32]},
    {"cpu_history": [101, 32]}, {"cpu_history": [0]}, {"cpu_history": "32"}])
def test_reject_monitor_extensions(samples, extra):
    samples[0]["metrics"].update(extra)
    with pytest.raises(InvalidFrame):
        encode(samples[0])


@pytest.mark.parametrize("light", [True, False, None, 0, 1, "false", []])
def test_light_strict_and_legacy(samples, light):
    frame = samples[0]
    assert "light" not in decode(encode(frame))
    frame["light"] = light
    if type(light) is bool:
        assert decode(encode(frame))["light"] is light
    else:
        with pytest.raises(InvalidFrame):
            encode(frame)
