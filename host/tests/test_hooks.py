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
        raw = json.dumps(dict(PRIVATE, hook_event_name=name, tool_name="request_user_input",
                              tool_use_id="private-call")).encode()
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


def test_isolated_process_with_and_without_listener(tmp_path, monkeypatch):
    # 相对 HOME 避免 macOS 临时目录超出 Unix 套接字的路径长度。
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", ".")
    raw = json.dumps(dict(PRIVATE, hook_event_name="UserPromptSubmit")).encode()

    def send():
        result = subprocess.run([sys.executable, "-I", "-S", hook.__file__], input=raw,
                                env={"HOME": "."}, capture_output=True, timeout=2)
        assert result.returncode == 0 and result.stdout == result.stderr == b""

    with listen() as sock:
        send()
        event = receive(sock)
        assert event.kind == "start" and "private" not in str(vars(event))
    send()
    assert not hook.endpoint().exists()


def test_install_and_remove_only_unchanged_file(tmp_path):
    root = tmp_path / ".codex"
    root.mkdir()
    config = root / "config.toml"
    config.write_text("# existing")
    target = root / "hooks.json"

    def run(flag):
        return subprocess.run([sys.executable, ROOT / "tools/hooks_config.py", flag],
                              capture_output=True, env={"HOME": str(tmp_path)}).returncode

    assert run("--install") == 0
    assert target.stat().st_mode & 0o777 == 0o600
    full = target.read_bytes()
    assert run("--remove-questions") == 0
    basic = target.read_bytes()
    assert set(json.loads(basic)["hooks"]) == set(hook.KINDS) - {"PreToolUse", "PostToolUse"}
    assert run("--remove-questions") and target.read_bytes() == basic
    assert run("--add-questions") == 0 and target.read_bytes() == full
    assert run("--add-questions") and target.read_bytes() == full
    backups = list(root.glob("hooks.json.momodesk-*"))
    assert {p.read_bytes() for p in backups} == {basic, full}
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in backups + [target])
    assert run("--remove") == 0 and not target.exists()
    target.write_text('{"hooks":{}}')
    assert run("--install") and run("--remove")
    assert run("--add-questions") and run("--remove-questions")
    assert target.read_text() == '{"hooks":{}}' and config.read_text() == "# existing"
    target.unlink()
    target.symlink_to(backups[0])
    assert run("--add-questions") and run("--remove-questions") and target.is_symlink()
