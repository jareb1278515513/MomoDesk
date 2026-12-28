"""前台命令入口。诊断不打开设备或读取真实会话。"""

import argparse
import json
import platform
import sys
from contextlib import nullcontext
from importlib.metadata import version

from .demo import Demo, describe
from .device import VirtualDevice
from .protocol import PETS
from .replay import events, scenario
from .transport import serial


def _demo(args):
    if args.replay is None:
        source = nullcontext(scenario())
    elif args.replay == "-":
        source = nullcontext(sys.stdin.buffer)
    else:
        source = open(args.replay, "rb")
    device = VirtualDevice()
    with source as rows, serial(args.transport, device) as link:
        print(f"演示模式 demo · {args.transport} · 虚拟设备 · 模拟时间")
        demo = Demo(args.pet, link)
        for ms in demo.play(events(rows)):
            suffix = "" if demo.connected else "  [模拟断线]"
            print(describe(device, ms) + suffix)
        print(f"演示结束 · 已接收 {device.accepted} 帧 · 提醒 {device.plays} 次")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="momodesk", description="默默桌宠 Mac 助手")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="检查本地运行环境")
    commands.add_parser("scenario", help="向标准输出生成合成事件 JSONL")
    demo = commands.add_parser("demo", help="快速回放至虚拟设备")
    demo.add_argument("--transport", choices=("memory", "pty"), default="memory")
    demo.add_argument("--pet", choices=PETS, default="cat", help="初始形象")
    demo.add_argument("--replay", metavar="FILE", help="合成事件 JSONL 文件，- 代表标准输入")
    commands.add_parser("ports", help="仅列出微雪串口候选，不打开设备")
    usb = commands.add_parser("show", help="向明确选定的 MomoDesk 板发送合成演示")
    usb.add_argument("--port", required=True)
    usb.add_argument("--pet", choices=PETS, default="cat")
    usb.add_argument("--page", choices=("codex", "performance", "unread", "cycle"),
                     default="cycle")
    usb.add_argument("--seconds", type=int, default=76)
    usb.add_argument("--brightness", type=int, default=60)
    args = parser.parse_args(argv)
    if args.command in ("ports", "show"):
        from .usb import candidates, show
        if args.command == "ports":
            for path in candidates():
                print(path, "USB 1a86:55d3")
            return 0
        if not 10 <= args.brightness <= 100 or args.seconds < 1:
            parser.error("亮度应为 10–100，秒数应为正整数")
        try:
            return show(args)
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
    if args.command == "doctor":
        print(f"MomoDesk {version('momodesk')} · Python {platform.python_version()}")
        print("USB 串口未连接（未探测） · 真实事件尚未验证（桌面端 / CLI）")
        print("真实来源状态 unknown · 未请求系统权限 · 无有效帧")
    elif args.command == "scenario":
        for row in scenario():
            print(json.dumps(row, separators=(",", ":")))
    else:
        try:
            _demo(args)
        except OSError:
            print("无法读取演示文件或访问虚拟串口", file=sys.stderr)
            return 1
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
    return 0
