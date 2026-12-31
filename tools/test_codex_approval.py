"""独立测试客户端与真实 CLI App Server，仅临时目录、回环模型和标准流。

模拟模型请求一次只读 pwd 审批。测试客户端从不回复审批，只撤销自建的测试轮次。
MomoDesk 只通过现有只读 Metadata 与 Monitor 取状态。
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import tempfile
from threading import Thread
import time

from momodesk.live import snapshot
from momodesk.server import Metadata, Monitor
from momodesk.state import Event, Tasks
from momodesk.trace import Trace, STATES
from momodesk.usb import Usb
from momodesk.verify import Target


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        if self.server.called:
            self.send_error(400)
            return
        self.server.called = True
        names = [tool.get("name") for tool in payload.get("tools", [])]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        name = "exec_command" if "exec_command" in names else "shell_command"
        key = "cmd" if name == "exec_command" else "command"
        args = {key: "pwd", "sandbox_permissions": "require_escalated",
                "justification": "MomoDesk isolated approval test"}
        for event in [
            {"type": "response.created", "response": {"id": "local"}},
            {"type": "response.output_item.done", "output_index": 0,
             "item": {"type": "function_call", "name": name, "call_id": "fixture",
                      "arguments": json.dumps(args)}},
            {"type": "response.completed", "response": {"id": "local", "status": "completed"}},
        ]:
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())


class Pipe:
    def __init__(self, proc):
        self.proc = proc
        self.lines = Queue()
        self.notices = set()
        Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)

    def send(self, data):
        self.proc.stdin.write(data.encode() + b"\n")
        self.proc.stdin.flush()

    def recv(self, timeout):
        line = self.lines.get(timeout=timeout)
        row = json.loads(line)
        if "method" in row:
            self.notices.add(row["method"])
        return line

    def test_call(self, method, params):
        assert method in ("thread/start", "turn/start", "turn/interrupt")
        self.send(json.dumps({"id": 900, "method": method, "params": params}))
        while True:
            row = json.loads(self.recv(10))
            if "method" not in row and row.get("id") == 900:
                if "result" not in row:
                    raise RuntimeError("测试客户端请求失败 " + method)
                return row["result"]

    def wait_for(self, method):
        for _ in range(80):
            if method in self.notices:
                return
            if "turn/completed" in self.notices:
                raise RuntimeError("未进入审批等待，测试轮次已结束")
            self.recv(10)
        raise RuntimeError("未观察到指定事件 " + method)


def confirm(link, trace, task):
    if not link:
        return
    value = snapshot(task, "neon", 60)
    value["mode"] = "demo"
    until = time.monotonic() + 12
    while (now := time.monotonic()) < until:
        link.send(value, now)
        if not link.port:
            raise RuntimeError("测试串口已断开或占用")
        trace.board(link)
        if trace.mismatches:
            raise RuntimeError("板端回报与快照不一致")
        if trace.last_report and STATES[trace.last_report[0]] == task.state:
            return trace.last_report[2]
        time.sleep(0.05)
    raise TimeoutError("未收到指定状态的板端回报")


def exercise(pipe, link):
    trace = Trace()
    client = Metadata(pipe)
    thread = pipe.test_call("thread/start", {
        "sandbox": "read-only", "approvalPolicy": "on-request", "approvalsReviewer": "user",
        "ephemeral": False,
    })["thread"]["id"]
    turn = pipe.test_call("turn/start", {"threadId": thread, "input": [
        {"type": "text", "text": "test"}]})["turn"]["id"]
    try:
        pipe.wait_for("item/commandExecution/requestApproval")
        print("收到命令审批请求，未答复", flush=True)
        assert client.status(thread) == ("active", {"waitingOnApproval"})
        target = Target(Event("start", hashlib.sha256(turn.encode()).hexdigest(),
                              source="hooks"), thread)
        assert target.sample(client) == ("active", {"waitingOnApproval"})
        print("确认 waitingOnApproval", flush=True)
        monitor, tasks = Monitor(), Tasks("server")
        for event in monitor.sample(client):
            tasks.update(0, event)
        waiting = tasks.update(1)
        assert waiting.state == "waiting" and waiting.waiting == 1
        print("助手 waiting", flush=True)
        before = confirm(link, trace, waiting)
    finally:
        pipe.test_call("turn/interrupt", {"threadId": thread, "turnId": turn})
        pipe.wait_for("turn/completed")
    assert client.status(thread) == ("idle", set())
    for event in monitor.sample(client):
        tasks.update(2, event)
    cleared = tasks.update(3)
    assert cleared.state == "unknown" and cleared.waiting == tasks.notices == 0
    after = confirm(link, trace, cleared)
    assert before == after
    print("测试轮次取消后等待已清除，助手 unknown，提醒 0 次")


def local_model(home, model):
    model.called = False
    home.mkdir()
    (home / "config.toml").write_text(f"""
model = "gpt-5"
model_provider = "fixture"
[model_providers.fixture]
name = "Local fixture"
base_url = "http://127.0.0.1:{model.server_port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
""")
    Thread(target=model.serve_forever, daemon=True).start()


def check(exe, port):
    link = Usb(port) if port else None
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as model:
        home = Path(tmp) / ".codex"
        local_model(home, model)
        try:
            with subprocess.Popen(
                [exe, "app-server", "--listen", "stdio://"], cwd=tmp, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={"PATH": os.environ["PATH"], "HOME": tmp, "CODEX_HOME": str(home),
                     "NO_PROXY": "127.0.0.1,localhost", "LANG": "en_US.UTF-8"}
            ) as proc:
                try:
                    exercise(Pipe(proc), link)
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        finally:
            if link:
                link.close()
            model.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", default=shutil.which("codex"))
    parser.add_argument("--port", help="可选，向已选设备同步受控审批与取消并核对回传")
    args = parser.parse_args()
    check(args.codex, args.port)
