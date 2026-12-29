"""可选集成测试。真实 CLI + 回环假模型，临时 HOME，不使用真实账号。"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from momodesk.live import exec_events
from momodesk.state import Tasks
from threading import Thread


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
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


def check(exe, fail):
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Model) as model:
        model.fail = fail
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
            result = subprocess.run(
                [exe, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
                 "--json", "test"], cwd=tmp, capture_output=True, timeout=25,
                env={"PATH": os.environ["PATH"], "HOME": tmp, "CODEX_HOME": str(home),
                     "NO_PROXY": "127.0.0.1,localhost", "LANG": "en_US.UTF-8"})
        finally:
            model.shutdown()
        events = [json.loads(line)["type"] for line in result.stdout.splitlines()]
        print("受控失败" if fail else "正常返回", result.returncode, events)
        assert "turn.started" in events
        assert ("turn.failed" if fail else "turn.completed") in events
        tasks = Tasks("exec")
        observed = [tasks.update(i, event).state
                    for i, event in enumerate(exec_events(result.stdout.splitlines()))]
        assert observed == ["running", "failed" if fail else "completed"]
        print("助手", observed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", default=shutil.which("codex"))
    args = parser.parse_args()
    for fail in [False, True]:
        check(args.codex, fail)
