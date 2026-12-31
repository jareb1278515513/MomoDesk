"""A11。临时用户目录、回环模型和真实 CLI 审批。只撤销测试轮次，绝不答复审批。"""
import argparse
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Queue, Empty
import shutil
import subprocess
import tempfile
from threading import Thread
import time

from websockets.sync.client import unix_connect

from momodesk import hook, preferences, usb
from momodesk.server import Metadata
from test_codex_approval import Fixture, Pipe, local_model


class SocketClient(Pipe):
    """测试请求只在自建的 App Server 连接中发送，菜单栏另行读取元数据。"""
    def __init__(self, connection):
        self.connection = connection
        self.notices = set()

    def send(self, data):
        self.connection.send(data)

    def recv(self, timeout):
        line = self.connection.recv(timeout=timeout)
        event = json.loads(line)
        if "method" in event:
            self.notices.add(event["method"])
        return line


@contextmanager
def launch(args, env):
    with subprocess.Popen(args, cwd=env["HOME"], env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()


def wait_line(queue, pattern, timeout=9):
    end = time.monotonic() + timeout
    try:
        while time.monotonic() < end:
            line = queue.get(timeout=max(.01, end-time.monotonic()))
            if pattern in line:
                return
    except Empty:
        pass
    raise RuntimeError("应用未回报预期状态 " + pattern)


def test_run(binary, env, client, prefs, restart):
    base = Path(env["HOME"]) / "Library/Application Support/MomoDesk"
    path = base / "events.sock"
    output = Queue()

    def read_lines(proc):
        for line in proc.stdout:
            output.put(line.decode(errors="replace"))

    seconds = 9 if restart else 21
    with launch([binary, "--diagnose", str(seconds)], env) as proc:
        Thread(target=read_lines, args=(proc,), daemon=True).start()
        link = "已连接" if prefs.port else "请选择设备"
        restored = link + " unknown 等待=0 页面=performance"
        wait_line(output, restored)
        print("固定性能页已恢复" if restart else "已启动固定性能页", flush=True)
        if not restart:
            thread = client.test_call("thread/start", {
                "sandbox": "read-only", "approvalPolicy": "on-request",
                "approvalsReviewer": "user", "ephemeral": False,
            })["thread"]["id"]
            turn = client.test_call("turn/start", {"threadId": thread, "input": [
                {"type": "text", "text": "test"}]})["turn"]["id"]
            try:
                client.wait_for("item/commandExecution/requestApproval")
                # 只模拟起始 Hook。等待与解除必须来自应用自身的核验器。
                hook.forward(json.dumps({"hook_event_name": "UserPromptSubmit",
                                         "session_id": thread, "turn_id": turn}), path)
                wait_line(output, link + " waiting 等待=1 页面=codex")
                print("CLI 请求审批，应用已切到 Codex 等待", flush=True)
                time.sleep(3)
            finally:
                client.test_call("turn/interrupt", {"threadId": thread, "turnId": turn})
                client.wait_for("turn/completed")
            wait_line(output, restored)
            print("测试轮次已取消，等待解除并返回性能页", flush=True)
        code = proc.wait(timeout=seconds+8)
        wait_line(output, "结束 ", timeout=2)
        if code != (0 if prefs.port else 1):
            raise RuntimeError("应用回传检查失败")
    if path.with_suffix(".recover").exists() or preferences.load(base/"preferences.json") != prefs:
        raise RuntimeError("未释放 Hook 入口或偏好发生变化")


def main(exe, port):
    binary = Path(__file__).resolve().parents[1]/"host/dist/MomoDesk.app/Contents/MacOS/MomoDesk"
    if not exe or not binary.is_file():
        raise SystemExit("请先构建应用并安装 Codex CLI")
    prefs = preferences.Preferences(pet="neon", brightness=64, page="performance", verify=True)
    if port:
        prefs = prefs.choose(port, usb.candidates())
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as model:
        home = Path(tmp)/".codex"
        local_model(home, model)
        control = home/"app-server-control"/"app-server-control.sock"
        control.parent.mkdir(mode=0o700)
        env = {"PATH": os.environ["PATH"], "HOME": tmp, "CODEX_HOME": str(home),
               "NO_PROXY": "127.0.0.1,localhost", "LANG": "en_US.UTF-8"}
        prefs_file = Path(tmp)/"Library/Application Support/MomoDesk/preferences.json"
        preferences.save(prefs, prefs_file)
        try:
            with launch([exe, "app-server", "--listen", "unix://"+str(control)], env) as server:
                deadline = time.monotonic()+10
                while not control.is_socket():
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("隔离的 CLI App Server 未启动")
                    time.sleep(.05)
                with unix_connect(str(control), proxy=None, compression=None, open_timeout=4) as conn:
                    client = SocketClient(conn)
                    Metadata(client)
                    for restart in (False, True):
                        test_run(binary, env, client, prefs, restart)
        finally:
            model.shutdown()
    print("应用两次退出已释放入口。电子表情、64% 亮度与性能页偏好保留。", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", help="省略时不使用设备，指定时请先退出其他观察器")
    parser.add_argument("--codex", default=shutil.which("codex"))
    args = parser.parse_args()
    main(args.codex, args.port)
