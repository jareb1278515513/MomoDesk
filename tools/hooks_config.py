"""默认仅打印路径已展开的配置。安装与撤销均拒绝覆盖其他配置。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import tempfile


def render():
    root = Path(__file__).resolve().parents[1] / "host"
    config = json.loads((root / "examples/hooks.json").read_text())
    for groups in config["hooks"].values():
        hook = groups[0]["hooks"][0]
        hook["command"] = shlex.join([str(root / ".venv/bin/python"), "-I", "-S",
                                     str(root / "src/momodesk/hook.py")])
    return config


def encode(config):
    return json.dumps(config, indent=2, ensure_ascii=False) + "\n"


def change_questions(path, before, after, parser):
    if path.is_symlink() or not path.is_file() or path.read_text() != before:
        parser.error("仅支持未改动的 MomoDesk 配置，未写入。请核对已有事件组。")
    backup = path.with_name("hooks.json.momodesk-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    with backup.open("x") as file:
        backup.chmod(0o600)
        file.write(before)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as file:
        tmp = Path(file.name)
        file.write(after)
    try:
        if path.is_symlink() or path.read_text() != before or backup.read_text() != before:
            parser.error("配置已变化或备份校验失败，未替换。")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    if path.read_text() != after:
        parser.error("回读校验失败，请检查同目录备份。")
    print("已更新问答事件，原配置备份", backup.name)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true")
    group.add_argument("--remove", action="store_true")
    group.add_argument("--add-questions", action="store_true", help="将原有五项升级为七项")
    group.add_argument("--remove-questions", action="store_true", help="仅撤销两项问答事件")
    args = parser.parse_args()
    config = render()
    payload = encode(config)
    basic = encode({"hooks": {name: groups for name, groups in config["hooks"].items()
                              if name not in ("PreToolUse", "PostToolUse")}})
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
    elif args.add_questions:
        change_questions(path, basic, payload, parser)
    elif args.remove_questions:
        change_questions(path, payload, basic, parser)
    elif args.remove:
        if path.is_symlink() or not path.is_file() or path.read_text() not in (payload, basic):
            parser.error("文件不存在或已有其他更改，未移除。请仅移除 MomoDesk 的事件组。")
        path.unlink()
        print("已撤销用户级 MomoDesk 配置")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
