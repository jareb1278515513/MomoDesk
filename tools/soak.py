"""实机稳定性核对。只输出时间、资源和连接统计，不存任务、串口标识或消息。"""
import argparse
from time import monotonic, time

from Foundation import NSDate, NSRunLoop
import objc
import psutil

from momodesk.lifecycle import Lifecycle
from momodesk.preferences import load
from momodesk.runtime import Runtime


def run(seconds):
    prefs = load()
    if not prefs.serial:
        raise SystemExit("请先配对")
    app = Runtime(prefs)
    notifications = Lifecycle.alloc().init()
    notifications.attach_(app)
    process = psutil.Process()
    initial = time()
    next_log = 0
    since = None
    recoveries = []
    samples = []
    connected = False
    errors = 0
    app.start()
    try:
        while time() - initial < seconds:
            with objc.autorelease_pool():
                NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.5))
            view = app.view
            if not app.worker.is_alive() or (view.updated and monotonic()-view.updated > 8):
                raise RuntimeError("工作循环未及时响应")
            age = time()-initial
            ready = view.connection == "已连接"
            if connected != ready:
                if ready and since is not None:
                    recoveries.append(round(age-since, 1))
                    since = None
                elif not ready:
                    since = age
                print(f"{age:.1f}s {view.connection} 断开至恢复秒数={recoveries}", flush=True)
                connected = ready
            errors = max(errors, view.mismatches)
            if age >= next_log:
                next_log += 60
                samples.append(round(process.memory_info().rss/1048576, 1))
                print(f"{age:.0f}s RSS={samples[-1]}MiB 回传={view.reports} 不符={errors} "
                      f"启动标记={view.boots} 锁屏={notifications.locks} "
                      f"休眠={notifications.sleeps} 唤醒={notifications.wakes}", flush=True)
        print(f"结束 {time()-initial:.1f}s RSS={samples} 回传={view.reports} "
              f"不符={errors} 启动标记={view.boots} 断开至恢复秒数={recoveries} "
              f"锁屏={notifications.locks} 休眠={notifications.sleeps} 唤醒={notifications.wakes}", flush=True)
        return int(not connected or not view.reports or errors > 0)
    finally:
        notifications.detach()
        app.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=1800)
    raise SystemExit(run(parser.parse_args().seconds))
