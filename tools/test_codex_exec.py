"""可选集成测试。真实 CLI + 回环假模型，临时 HOME，不使用真实账号。"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
from threading import Event, Thread
import time

from momodesk.live import exec_events, snapshot
from momodesk.state import Tasks
from momodesk.usb import Usb

from check_board import REPORT


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.server.interrupt:
            self.server.requested.set()
            self.server.done.wait(timeout=15)
            return
        if self.server.fail:
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in [
            {"type": "response.created", "response": {"id": "local"}},
            {"type": "response.output_item.done", "output_index": 0,
             "item": {"type": "message", "role": "assistant", "id": "test",
                      "content": [{"type": "output_text", "text": "test"}]}},
            {"type": "response.completed", "response": {"id": "local", "status": "completed"}},
        ]:
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())


def check(exe, fail, *, interrupt=False):
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Model) as model:
        model.fail = fail
        model.interrupt = interrupt
        model.requested = Event()
        model.done = Event()
        Thread(target=model.serve_forever, daemon=True).start()
        home = Path(tmp) / ".codex"
        home.mkdir()
        (home / "config.toml").write_text(f"""
model = "gpt-5"
model_provider = "local_fixture"
[model_providers.local_fixture]
name = "Local fixture"
base_url = "http://127.0.0.1:{model.server_port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
""")
        try:
            proc = subprocess.Popen(
                [exe, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
                 "--json", "test"], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={"PATH": os.environ["PATH"], "HOME": tmp, "CODEX_HOME": str(home),
                     "NO_PROXY": "127.0.0.1,localhost", "LANG": "en_US.UTF-8"})
            try:
                if interrupt:
                    assert model.requested.wait(timeout=10)
                    proc.send_signal(signal.SIGINT)
                output, _ = proc.communicate(timeout=10 if interrupt else 25)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        finally:
            model.done.set()
            model.shutdown()
        events = [json.loads(line)["type"] for line in output.splitlines()]
        print("受控中断" if interrupt else "受控失败" if fail else "正常返回", proc.returncode, events)
        assert "turn.started" in events
        tasks = Tasks("exec")
        observed = [tasks.update(i, event)
                    for i, event in enumerate(exec_events(output.splitlines()))]
        states = [task.state for task in observed]
        print("助手", states)
        if interrupt:
            assert states == ["running", "unknown"] and tasks.notices == 0
        else:
            assert states == ["running", "failed" if fail else "completed"]
        return observed


def verify_board(port, runs):
    """将受控 CLI 返回的匿名状态逐项回放，每项等待对应序号的板端报告。"""
    link = Usb(port)
    buffer = bytearray()
    counts = []
    try:
        for pet, tasks in zip(("cat", "neon"), runs, strict=True):
            for task in tasks:
                value = snapshot(task, pet, 60)
                first = link.sent + 1
                limit = time.monotonic() + 10
                while (now := time.monotonic()) < limit:
                    # 首次打开后设备可能仍在启动。保持与前台观察器相同的心跳。
                    link.send(value, now)
                    if not link.port:
                        raise RuntimeError("设备不可用或串口已占用")
                    buffer.extend(link.port.read(512))
                    if b"\n" not in buffer:
                        if len(buffer) > 1024:
                            buffer.clear()
                        time.sleep(0.05)
                        continue
                    line, _, buffer = buffer.partition(b"\n")
                    match = REPORT.fullmatch(line.strip())
                    if not match:
                        continue
                    seq, state, neon, page, level, plays, _, _, missing = map(int, match.groups())
                    if not first <= seq <= link.session.seq:
                        print("等待当前帧，板端序号", seq, "状态", state)
                        continue
                    expected = {"running": 0, "completed": 1, "failed": 3}[task.state]
                    assert (state, neon, page, level, missing) == (expected, int(pet == "neon"), 0, 60, 0)
                    print("板端确认", seq, pet, task.state, "累计提醒", plays)
                    counts.append(plays)
                    break
                else:
                    raise TimeoutError("未收到对应状态的板端报告")
        assert [v - counts[0] for v in counts] == [0, 1, 1, 1]
    finally:
        link.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", default=shutil.which("codex"))
    parser.add_argument("--interrupt", action="store_true", help="额外核对隔离 CLI 的 SIGINT 事件")
    parser.add_argument("--port", help="向已确认的设备回放受控测试状态并核对回传")
    args = parser.parse_args()
    runs = [check(args.codex, fail) for fail in (False, True)]
    if args.interrupt:
        check(args.codex, False, interrupt=True)
    if args.port:
        verify_board(args.port, runs)
