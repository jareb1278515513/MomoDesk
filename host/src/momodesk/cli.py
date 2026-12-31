"""前台命令入口。诊断不打开设备或读取真实会话。"""

import argparse
import json
import os
import platform
import sys
import tempfile
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path

from .demo import Demo, describe
from .device import VirtualDevice
from .protocol import PAGES, PETS
from .replay import events, scenario
from .transport import serial


def _project(args):
    from . import hook

    config = hook.CONFIG
    root = os.path.abspath(os.path.expanduser(args.directory))
    try:
        rules = hook.project_rules(config)
        if args.alias is not None or args.remove:
            if args.alias is not None and not hook.PROJECT.fullmatch(args.alias):
                print("简称须为 1 到 12 位英文、数字、减号或下划线，以英文或数字开头", file=sys.stderr)
                return 2
            if args.alias is not None and not os.path.isdir(root):
                print("请指定已有项目目录", file=sys.stderr)
                return 2
            matches = [k for k in rules if str(hook.project_root(k)) == root]
            if args.remove and not matches:
                print("该目录没有单独的映射", file=sys.stderr)
                return 1
            for key in matches:
                del rules[key]
            if args.alias is not None:
                rules[matches[0] if matches else root] = args.alias
            raw = (json.dumps(rules, indent=2, ensure_ascii=False) + "\n").encode()
            if len(raw) > hook.MAX_CONFIG:
                raise ValueError
            with tempfile.TemporaryDirectory(dir=config.parent) as folder:
                temp = Path(folder) / "projects.local.json"
                temp.write_bytes(raw)
                temp.chmod(0o600)
                temp.replace(config)
        print("当前匹配", hook.project_alias(root, config) or "—")
        return 0
    except (ValueError, OSError, RecursionError):
        print("无法处理项目映射，请检查本地配置格式、大小或权限", file=sys.stderr)
        return 1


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
    doctor = commands.add_parser("doctor", help="检查本地运行环境")
    doctor.add_argument("--codex", action="store_true", help="只读检查现有 App Server")
    badges = commands.add_parser("badges", help="只读检查三个应用的 Dock 角标，不连接设备")
    badges.add_argument("--seconds", type=int, default=0, help="持续核对时间，每 10 秒一次")
    from .preferences import HOLDS, INTERVALS, MODES
    settings = commands.add_parser("settings", help="查看或修改菜单栏偏好，下次启动生效")
    settings.add_argument("--page", choices=MODES)
    settings.add_argument("--pet", choices=PETS)
    settings.add_argument("--brightness", type=int)
    settings.add_argument("--hold", type=int, choices=HOLDS)
    settings.add_argument("--interval", type=int, choices=INTERVALS)
    settings.add_argument("--port", help="指定已确认的端口，none 解除配对")
    for option in ("light", "verify", "badges"):
        settings.add_argument("--" + option, action=argparse.BooleanOptionalAction)
    commands.add_parser("menu", help="启动 macOS 菜单栏助手")
    commands.add_parser("scenario", help="向标准输出生成合成事件 JSONL")
    demo = commands.add_parser("demo", help="快速回放至虚拟设备")
    demo.add_argument("--transport", choices=("memory", "pty"), default="memory")
    demo.add_argument("--pet", choices=PETS, default="cat", help="初始形象")
    demo.add_argument("--replay", metavar="FILE", help="合成事件 JSONL 文件，- 代表标准输入")
    commands.add_parser("ports", help="仅列出微雪串口候选，不打开设备")
    project = commands.add_parser("project", help="查看或设置本机项目简称")
    project.add_argument("directory", nargs="?", default=".")
    action = project.add_mutually_exclusive_group()
    action.add_argument("--set", dest="alias", help="添加或替换该目录的简称")
    action.add_argument("--remove", action="store_true", help="移除该目录的映射")
    multi = commands.add_parser("multi", help="演示五项任务分批完成、两次等待，持续 38 秒")
    multi.add_argument("--port", help="指定开发板时同时核对板端回报")
    multi.add_argument("--pet", choices=PETS, default="cat")
    usb = commands.add_parser("show", help="向明确选定的 MomoDesk 板发送合成演示")
    usb.add_argument("--port", required=True)
    usb.add_argument("--pet", choices=PETS, default="cat")
    usb.add_argument("--page", choices=("codex", "performance", "unread", "cycle"),
                     default="cycle")
    usb.add_argument("--seconds", type=int, default=76)
    usb.add_argument("--brightness", type=int, default=60)
    for name in ("live", "trace"):
        tracing = name == "trace"
        help_text = "显示脱敏事件时间线并核对板端回传" if tracing else "只读观察 Codex"
        live = commands.add_parser(name, help=help_text)
        live.add_argument("--source", choices=("exec", "hooks", "server", "mac"),
                          required=not tracing, default="hooks")
        live.add_argument("--page", choices=("auto", *PAGES), help="固定页或自动，等待与异常优先")
        live.add_argument("--no-metrics", dest="metrics", action="store_false", help="关闭性能采样")
        live.add_argument("--badges", action="store_true", help="额外读取三款应用的 Dock 数字角标")
        live.add_argument("--port", help="省略端口时只在终端观察")
        live.add_argument("--pet", choices=PETS, default="cat")
        live.add_argument("--brightness", type=int, default=60)
        live.add_argument("--seconds", type=int, default=600 if tracing else 0)
        live.add_argument("--verify", action="store_true",
                          help="仅 hooks，允许在本机内存中使用会话 ID 只读核验轮次元数据")
        live.add_argument("--recover", action="store_true",
                          help="搭配 --verify，允许模型请求携带本机会话 ID 以接续正在执行的主轮次")
    args = parser.parse_args(argv)
    if args.command == "menu":
        if sys.platform != "darwin":
            parser.error("菜单栏助手仅在 macOS 可用")
        from .menu import run
        return run()
    if args.command == "settings":
        from dataclasses import replace
        from . import preferences
        from .usb import candidates
        try:
            value = preferences.load()
            changes = {k: v for k, v in vars(args).items()
                       if k not in ("port", "command") and v is not None}
            if args.port:
                value = value.choose("" if args.port == "none" else args.port, candidates())
            if changes or args.port:
                value = replace(value, **changes)
                preferences.save(value)
            print(f"{MODES[value.page]} · {value.pet} · 亮度 {value.brightness}% · "
                  f"灯光 {'开' if value.light else '关'} · 完成 {value.hold} 秒 · "
                  f"轮播 {value.interval} 秒 · {'已配对' if value.port else '未配对'} · "
                  f"核验接续 {'开' if value.verify else '关'} · 角标 {'开' if value.badges else '关'}")
            return 0
        except (OSError, ValueError):
            print("无法保存，请检查设备、偏好目录、亮度和角标开关", file=sys.stderr)
            return 1
    if args.command == "badges":
        from .dock import watch
        if args.seconds < 0:
            parser.error("秒数不能为负数")
        try:
            return watch(args.seconds)
        except KeyboardInterrupt:
            return 0
    if args.command == "project":
        return _project(args)
    if args.command == "multi":
        from .multi import run
        try:
            return run(args)
        except KeyboardInterrupt:
            return 0
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
    if args.command in ("live", "trace"):
        from .live import run
        if args.page is None:
            args.page = "performance" if args.source == "mac" else "auto"
        if args.source == "mac" and not args.metrics:
            parser.error("独立监控 Mac 需要性能采样")
        if args.page == "unread" and not args.badges:
            parser.error("查看角标需要显式指定 --badges")
        if args.verify and args.source != "hooks":
            parser.error("--verify 只适用于 hooks")
        if args.recover and not args.verify:
            parser.error("--recover 需要 --verify")
        if args.seconds < 0 or not 10 <= args.brightness <= 100:
            parser.error("秒数不能为负数，亮度范围为 10–100")
        try:
            return run(args)
        except KeyboardInterrupt:
            return 0
        except BlockingIOError:
            print("观察入口正被占用，请先在旧观察器终端按 Ctrl+C", file=sys.stderr)
            return 1
        except (ValueError, OSError):
            print("观察器无法启动或通道异常，请检查端口、目录权限和占用情况", file=sys.stderr)
            return 1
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
        print("本次诊断未连接 USB 串口，也未探测设备")
        if args.codex:
            from .server import probe
            print(probe())
        else:
            print("本次未探测客户端，真实事件尚未验证 · unknown")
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
