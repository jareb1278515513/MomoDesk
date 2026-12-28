"""前台命令入口。诊断不打开设备或读取真实会话。"""

import argparse
import platform
from importlib.metadata import version


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="momodesk", description="默默桌宠 Mac 助手")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="检查本地运行环境")
    args = parser.parse_args(argv)
    if args.command == "doctor":
        print(f"MomoDesk {version('momodesk')} · Python {platform.python_version()}")
        print("USB 串口未连接（未探测） · 真实事件尚未验证（桌面端 / CLI）")
        print("真实来源状态 unknown · 未请求系统权限 · 无有效帧")
    return 0
