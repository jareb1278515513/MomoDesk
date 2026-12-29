import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from momodesk import hook
from momodesk.inbox import listen, receive

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = {"session_id": "private-session", "turn_id": "private-turn",
           "prompt": "private-prompt", "tool_input": {"command": "private-command"},
           "last_assistant_message": "private-response", "transcript_path": "/private/path"}


@pytest.mark.parametrize("name,kind", hook.KINDS.items())
def test_forward_and_exclusion(tmp_path, monkeypatch, name, kind):
    monkeypatch.chdir(tmp_path)
    path = Path("m/s")
    with listen(path) as sock:
        assert path.stat().st_mode & 0o777 == 0o600
        with pytest.raises(BlockingIOError), listen(path):
            pass
        raw = json.dumps(dict(PRIVATE, hook_event_name=name)).encode()
        hook.forward(raw, path)
        event = receive(sock)
        assert event.kind == kind and event.source == "hooks"
        assert "private" not in str(vars(event))
        assert hook.redact(dict(PRIVATE, hook_event_name=name, agent_id="child")) is None
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.sendto(b'["completed","private","private"]', str(path))
            assert receive(sock) is None
    assert not path.exists()


def test_example_and_silent_exit(tmp_path):
    config = json.loads(subprocess.check_output([sys.executable, ROOT / "tools/hooks_config.py"]))
    assert set(config["hooks"]) == set(hook.KINDS)
    for raw in [b"invalid-private", b"x" * (hook.MAX_INPUT + 10),
                json.dumps(dict(PRIVATE, hook_event_name="Stop")).encode()]:
        result = subprocess.run([sys.executable, "-I", "-S", hook.__file__], input=raw,
                                env={"HOME": str(tmp_path)}, capture_output=True, timeout=2)
        assert result.returncode == 0 and result.stdout == result.stderr == b""
    assert not list(tmp_path.iterdir())


def test_insecure_directory(tmp_path):
    folder = tmp_path / "public"
    folder.mkdir()
    os.chmod(folder, 0o755)
    with pytest.raises(PermissionError), listen(folder / "s"):
        pass
