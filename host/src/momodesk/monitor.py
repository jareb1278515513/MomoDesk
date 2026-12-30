"""只在后台采集。主循环仅读取带时效的内存快照。"""
from collections import deque
from dataclasses import dataclass
import re
import subprocess
import sys
from threading import Lock, Thread
import time

import psutil

from . import dock

POWER = {"charging": "充电中", "ac": "已接电", "battery": "电池供电"}


def percent(value):
    if type(value) in (int, float) and 0 <= value <= 100:
        return round(value)


class CPU:
    def __init__(self):
        self.ready = False

    def __call__(self):
        # psutil 的增量基线按线程维护。首次读取以及长时间休眠后重新预热。
        now = time.time()
        warmed = self.ready and 0 < now - self.last < 4
        self.ready = False
        value = psutil.cpu_percent(interval=None)
        self.ready = True
        self.last = now
        return percent(value) if warmed else None


def memory():
    info = psutil.virtual_memory()
    # 与 percent 一致。macOS 的 used 只统计 active + wired。
    if not 0 <= info.available <= info.total or not 0 < info.total <= 2**44:
        return None
    level = percent(info.percent)
    total = round(info.total / 2**20)
    if level is not None and total:
        return level, round((info.total - info.available) / 2**20), total


def battery():
    info = psutil.sensors_battery()
    if info is None or (level := percent(info.percent)) is None:
        return None, None
    if info.power_plugged is not True:
        return level, "battery" if info.power_plugged is False else None
    if sys.platform == "darwin":
        try:
            text = subprocess.check_output(["/usr/bin/pmset", "-g", "batt"], text=True,
                                           timeout=2, stderr=subprocess.DEVNULL)
            if re.search(r"InternalBattery[^\n]*%\s*;\s*charging\s*;", text):
                return level, "charging"
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    return level, "ac"


@dataclass(frozen=True)
class Reading:
    metrics: dict
    apps: dict
    badges: dict

    def summary(self):
        m = self.metrics
        values = [f"{label} {m[k]}%" if m[k] is not None else f"{label} —"
                  for k, label in (("cpu", "CPU"), ("ram", "内存"), ("battery", "电量"))]
        if "ram_total_mib" in m:
            values[1] += f' ({m["ram_used_mib"]/1024:.1f}/{m["ram_total_mib"]/1024:g} GiB)'
        if m.get("power"):
            values.append(POWER[m["power"]])
        if self.badges:
            values.append("角标 " + dock.describe(self.badges))
        return "  ".join(values)


class Monitor:
    def __init__(self, metrics=True, badges=False):
        self.badges = badges
        self.lock = Lock()
        self.cache = {}
        self.history = deque(maxlen=30)
        self.sources = {}
        if metrics:
            self.sources.update(cpu=(2, CPU()), ram=(2, memory),
                                battery=(30, battery))
        if badges:
            self.sources["dock"] = (10, dock.scan)

    def start(self, stop):
        for key, (period, fetch) in self.sources.items():
            Thread(target=self._worker, args=(key, period, fetch, stop),
                   name="momo-" + key, daemon=True).start()

    def _worker(self, key, period, fetch, stop):
        while not stop.is_set():
            tick = time.monotonic()
            self.sample(key, period, fetch)
            stop.wait(max(.1, tick + period - time.monotonic()))

    def sample(self, key, period, fetch):
        since = time.time()
        try:
            value = fetch()
        except Exception:
            # 系统 API 出错只影响本项。明确的不可用立即清空，卡住时由 read 淘汰。
            value = None
        with self.lock:
            if key == "cpu":
                last = self.cache.get(key)
                if not last or not last[0] < since < last[1]:
                    self.history.clear()
                self.history.append(value)
            self.cache[key] = since, since + period * 2, value

    def read(self):
        now = time.time()
        with self.lock:
            fresh = {k: v for k, (start, end, v) in self.cache.items() if start <= now < end}
            history = list(self.history) if "cpu" in fresh else []
        level, power = fresh.get("battery") or (None, None)
        values = fresh.get("dock") or {}
        badges = {k: values.get(k, "error") for k in dock.TARGETS} if self.badges else {}
        apps = {k: badges[k] if type(badges.get(k)) is int else None for k in dock.TARGETS}
        metrics = dict(cpu=fresh.get("cpu"), ram=None, battery=level, power=power)
        if fresh.get("ram"):
            metrics["ram"], metrics["ram_used_mib"], metrics["ram_total_mib"] = fresh["ram"]
        if any(v is not None for v in history):
            metrics["cpu_history"] = history
        return Reading(metrics, apps, badges)
