"""将示例中的解释器与脚本占位符替换为本机路径。只向 stdout 输出配置。"""
import json
from pathlib import Path
import shlex

root = Path(__file__).resolve().parents[1] / "host"
config = json.loads((root / "examples/hooks.json").read_text())
for groups in config["hooks"].values():
    hook = groups[0]["hooks"][0]
    hook["command"] = shlex.join([str(root / ".venv/bin/python"), "-I", "-S",
                                 str(root / "src/momodesk/hook.py")])
print(json.dumps(config, indent=2, ensure_ascii=False))
