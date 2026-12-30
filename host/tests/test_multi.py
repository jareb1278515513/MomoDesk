from types import SimpleNamespace

import pytest

from momodesk import multi
from momodesk.cli import main
from momodesk.protocol import decode
from momodesk.trace import STATES
from momodesk.usb import Usb


@pytest.mark.parametrize("pet", ["cat", "neon"])
@pytest.mark.parametrize("fault", ["ok", "drop", "count", "legacy", "done", "extra_notice"])
def test_nine_stages(monkeypatch, capsys, pet, fault):
    now = iter(range(multi.END+2))
    monkeypatch.setattr(multi, "time", SimpleNamespace(monotonic=lambda: next(now), sleep=lambda _: None))
    frames = []
    class Port:
        data = b""

        def close(self):
            pass

        def write(self, raw):
            value = decode(raw)
            frames.append(value)
            task, seq = value["task"], value["seq"]
            state = STATES.index(task["state"])
            running, waiting = task["active"] - task["waiting"], task["waiting"]
            size = len(task["project"])
            done = task["completed"]
            plays = int(task["notice"] is not None) + int(fault == "extra_notice" and done > 0)
            self.data = (f"MOMO seq={seq} state={state} pet={int(pet=='neon')} page=0 "
                         f"bl=60 plays={plays} fps10=121 psram=8000000 missing=0\n").encode()
            if not (fault == "drop" and waiting == 2):
                if fault == "count" and waiting == 2:
                    waiting = 1
                if fault == "done" and waiting == 2:
                    done += 1
                suffix = "" if fault == "legacy" else f" completed={done}"
                self.data += (f"MOMO tasks seq={seq} running={running} waiting={waiting} "
                              f"aliasLen={size}{suffix}\n").encode()
            return len(raw)

        def read(self, _):
            data, self.data = self.data, b""
            return data

    link = Usb("test", lambda: {"test": (1, 2, "abc")}, lambda _: Port())
    monkeypatch.setattr(multi, "Usb", lambda _: link)
    assert main(["multi", "--pet", pet, "--port", "test"]) == int(fault != "ok")
    assert link.port is None and all(v["pet"] == pet and v["mode"] == "demo" for v in frames)
    out = capsys.readouterr().out
    assert "运行 2" in out and "等待 2" in out and "MyLifeOS" in out and "本轮完成" in out
    assert "完成 5" in out and "本批已完成" in out
    waits = [v["task"] for v in frames if v["task"]["waiting"] == 2]
    assert {t["completed"] for t in waits} == {2, 3}
    assert all(t["state"] == "waiting" and t["id"] == "T2" and not t["notice"] for t in waits)
