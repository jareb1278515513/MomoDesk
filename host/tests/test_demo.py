import json

import pytest

from momodesk.cli import main
from momodesk.demo import Demo
from momodesk.device import VirtualDevice
from momodesk.protocol import decode
from momodesk.replay import events, scenario
from momodesk.transport import MemorySerial


class Capture(MemorySerial):
    def __init__(self):
        super().__init__(VirtualDevice())
        self.packets = []

    def write(self, data, now):
        self.packets.append((now, data))
        super().write(data, now)


@pytest.mark.parametrize("pet,other", [("neon", "cat"), ("cat", "neon")])
def test_demo_timeline_and_pet(pet, other):
    link = Capture()
    demo = Demo(pet, link)
    device = link.device
    states = {}
    for ms in demo.play(events(scenario())):
        device.tick(ms)
        states[ms] = device.state
    frames = {ms: decode(line) for ms, line in link.packets}
    assert frames[1500]["pet"] == pet and frames[1600]["pet"] == other
    assert frames[1500]["task"] == frames[1600]["task"] == frames[7600]["task"]
    assert frames[123000]["task"]["elapsed_s"] == 1
    assert frames[123000]["task"]["active"] == 1
    assert frames[123000]["pet"] == pet
    assert states[121499] == "completed" and states[121500] == "idle"
    assert states[123200] == states[127000] == states[136999] == "unknown"
    assert states[137000] == "offline" and states[137100] == "idle"
    assert device.seq == 1 and device.plays == 2
    assert all(frame["mode"] == "demo" for frame in frames.values())


def test_immediate_expiry_between_heartbeats_and_reconnect():
    link = Capture()
    demo = Demo("cat", link)
    rows = [
        {"ms": 0, "event": "start", "turn": "a"},
        {"ms": 10, "event": "disconnect"},
        {"ms": 20, "event": "stopped", "turn": "a"},
        {"ms": 100, "event": "reconnect"},
        {"ms": 500, "event": "switch"},
        {"ms": 5200, "event": "tick"},
    ]
    list(demo.play(events(rows)))
    assert [ms for ms, _ in link.packets] == [0, 0, 100, 500, 2500, 3020, 5020]
    assert link.device.plays == 0
    assert all(decode(line)["task"]["notice"] is None for _, line in link.packets)
    assert decode(link.packets[-1][1])["task"]["state"] == "idle"


def test_private_fields_never_reach_wire_or_errors(tmp_path, caplog, capsys):
    private = dict(session="secret-session", turn="secret-turn", event_id="secret-event",
                   request="secret-request", prompt="secret-prompt", key="fake-credential",
                   path="/private/demo/example", command="echo invisible", body="hidden-message")
    row = dict(private, ms=1, event="wait")
    link = Capture()
    list(Demo("cat", link).play(events([row])))
    path = tmp_path / "private.jsonl"
    path.write_text(json.dumps(row) + "\n" + json.dumps(dict(row, event=private["body"])))
    assert main(["demo", "--replay", str(path)]) == 2
    out, err = capsys.readouterr()
    assert "waiting" in out and "第 2 行" in err
    with pytest.raises(ValueError) as error:
        decode(json.dumps(row).encode())
    combined = out + err + caplog.text + str(error.value) + str(link.packets)
    for value in private.values():
        assert value not in combined
    assert list(tmp_path.iterdir()) == [path]


def test_only_stop_no_success_or_offline():
    link = Capture()
    rows = [{"ms": 0, "event": "Stop", "turn": "a"}, {"ms": 127000, "event": "tick"}]
    for ms in Demo("cat", link).play(events(rows)):
        link.device.tick(ms)
        assert link.device.state in ("idle", "unknown")
    assert link.device.state == "unknown" and link.device.plays == 0


def test_timeout_without_an_explicit_tick():
    link = Capture()
    rows = [{"ms": 10, "event": "disconnect"}, {"ms": 20000, "event": "reconnect"}]
    states = []
    for ms in Demo("neon", link).play(events(rows)):
        link.device.tick(ms)
        states.append((ms, link.device.state))
    assert states == [(0, "idle"), (10, "idle"), (10000, "offline"), (20000, "idle")]


def test_completion_survives_reconnect_without_extending_or_replaying():
    link = Capture()
    rows = [
        {"ms": 0, "event": "start", "turn": "a"},
        {"ms": 1000, "event": "completed", "turn": "a"},
        {"ms": 3000, "event": "disconnect"},
        {"ms": 60500, "event": "reconnect"},
        {"ms": 70000, "event": "switch"},
        {"ms": 122000, "event": "tick"},
    ]
    list(Demo("cat", link).play(events(rows)))
    frames = {ms: decode(data) for ms, data in link.packets}
    assert frames[60500]["task"]["state"] == "completed"
    assert frames[70000]["pet"] == "neon"
    assert frames[121000]["task"]["state"] == "idle"
    assert all(f["task"]["notice"] is None for ms, f in frames.items() if ms >= 60500)
    assert link.device.plays == 1
