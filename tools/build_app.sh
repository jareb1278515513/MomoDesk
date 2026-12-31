#!/bin/bash
# 在独立目录构建。验证成功后发布，旧构建留在项目忽略目录。
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname -s)" = Darwin || { echo "请在 macOS 构建" >&2; exit 1; }
mkdir -p .runtime host/dist
stage="$(mktemp -d "$PWD/.runtime/pack.XXXXXX")"
export PYINSTALLER_CONFIG_DIR="$PWD/.runtime/pyinstaller"
uv run --project host --locked --group build pyinstaller --log-level WARN \
  --workpath "$stage/work" --distpath "$stage/out" tools/MomoDesk.spec
bundle="$stage/out/MomoDesk.app"
plutil -lint "$bundle/Contents/Info.plist"
codesign --verify --strict --deep "$bundle"
"$bundle/Contents/MacOS/MomoDesk" --self-check
target="$PWD/host/dist/MomoDesk.app"
if [[ -e "$target" ]]; then
  if [[ -L "$target" || ! -f "$target/Contents/Info.plist" ]] ||
      [[ "$(plutil -extract CFBundleIdentifier raw "$target/Contents/Info.plist")" != "io.github.jareb1278515513.MomoDesk" ]]; then
    echo "目标路径有其他文件，原样保留。新应用位于 $bundle" >&2
    exit 1
  fi
  if lsof "$target/Contents/MacOS/MomoDesk" >/dev/null 2>&1; then
    echo "请先从菜单退出当前应用。新应用位于 $bundle" >&2
    exit 1
  fi
  mv "$target" "$stage/previous.app"
fi
if ! mv "$bundle" "$target"; then
  if [[ -d "$stage/previous.app" && ! -e "$target" ]]; then
    mv "$stage/previous.app" "$target"
  fi
  exit 1
fi
echo "已构建并通过自检 $target"
