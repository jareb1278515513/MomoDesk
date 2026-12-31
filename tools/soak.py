"""在真实菜单栏进程内核对 A12。仅显式诊断时输出脱敏计数。"""
import argparse
import os
from time import monotonic, time

import psutil

from momodesk import menu


class Observation:
    def __init__(self, seconds):
        self.process = psutil.Process()
        self.start = time()
        self.duration = seconds
        self.next_log = 0
        self.since = None
        self.previous = None
        self.was_ready = False
        self.recoveries = []
        self.samples = []
        self.exit_code = 1

    def __call__(self, runtime, notifications):
        view = runtime.view
        age = time()-self.start
        ready = view.connection == "已连接"
        if ready and self.since is not None:
            self.recoveries.append(round(age-self.since, 1))
            self.since = None
        elif self.was_ready and not ready:
            self.since = age
        self.was_ready = ready
        status = (view.connection, view.task.state, view.task.waiting, view.page)
        stalled = not runtime.worker.is_alive() or (view.updated and monotonic()-view.updated > 8)
        end = age >= self.duration or stalled
        if age >= self.next_log or end:
            self.next_log += 60
            self.samples.append(round(self.process.memory_info().rss/1048576, 1))
            self.log(f"{age:.1f}s RSS={self.samples[-1]}MiB 回传={view.reports} 不符={view.mismatches} "
                     f"启动标记={view.boots} 锁屏={notifications.locks} "
                     f"休眠={notifications.sleeps} 唤醒={notifications.wakes}")
        if status != self.previous:
            self.log(f"{age:.1f}s {view.connection} {view.task.state} 等待={view.task.waiting} "
                     f"页面={view.page} 断开至恢复秒数={self.recoveries}")
            self.previous = status
        if end:
            self.exit_code = int(not ready or not view.reports or view.mismatches > 0 or stalled)
            self.log(f"结束 {age:.1f}s RSS={self.samples} 失去响应={bool(stalled)} "
                     f"断开至恢复秒数={self.recoveries} 结果={self.exit_code}")
        return end

    @staticmethod
    def log(message):
        os.write(1, (message+"\n").encode())


def run(seconds):
    if not 1 <= seconds <= 86400:
        raise SystemExit("诊断时长应为 1 至 86400 秒")
    probe = Observation(seconds)
    menu.run(probe)
    return probe.exit_code


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=1800)
    raise SystemExit(run(parser.parse_args().seconds))
