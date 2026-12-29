"""默认仅打印路径已展开的配置。安装与撤销均拒绝覆盖其他配置。"""
import argparse
import json
from pathlib import Path
import shlex


def render():
    root = Path(__file__).resolve().parents[1] / "host"
    config = json.loads((root / "examples/hooks.json").read_text())
    for groups in config["hooks"].values():
        hook = groups[0]["hooks"][0]
        hook["command"] = shlex.join([str(root / ".venv/bin/python"), "-I", "-S",
                                     str(root / "src/momodesk/hook.py")])
    return config


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true")
    group.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    config = render()
    payload = json.dumps(config, indent=2, ensure_ascii=False) + "\n"
    path = Path.home() / ".codex/hooks.json"
    if args.install:
        if path.is_symlink() or path.exists():
            parser.error("用户已有 hooks.json，未覆盖。请只合并缺少的事件组。")
        with path.open("x") as file:
            path.chmod(0o600)
            file.write(payload)
        if json.loads(path.read_bytes()) != config:
            parser.error("回读校验失败")
        print("已安装用户级配置，请在 Codex 中审阅各个 Hook")
    elif args.remove:
        if path.is_symlink() or not path.is_file() or path.read_text() != payload:
            parser.error("文件不存在或已有其他更改，未移除。请仅移除 MomoDesk 的事件组。")
        path.unlink()
        print("已撤销用户级 MomoDesk 配置")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
