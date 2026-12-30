from types import SimpleNamespace

import pytest

from momodesk import multi
from momodesk.cli import main
from momodesk.protocol import decode
from momodesk.trace import STATES
from momodesk.usb import Usb


@pytest.mark.parametrize("pet", ["cat", "neon"])
@pytest.mark.parametrize("fault", ["ok", "drop", "count"])
def test_six_stages(monkeypatch, capsys, pet, fault):
    now = iter(range(34))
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
            self.data = (f"MOMO seq={seq} state={state} pet={int(pet=='neon')} page=0 "
                         "bl=60 plays=0 fps10=121 psram=8000000 missing=0\n").encode()
            if not (fault == "drop" and waiting == 2):
                if fault == "count" and waiting == 2:
                    waiting = 1
                self.data += (f"MOMO tasks seq={seq} running={running} waiting={waiting} "
                              f"aliasLen={size}\n").encode()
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
