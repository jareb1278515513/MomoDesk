#!/bin/bash
# 从已验收的 .app 生成 Finder 可解压的交付包，不替用户安装或注册登录项。
set -euo pipefail
cd "$(dirname "$0")/.."
bundle=host/dist/MomoDesk.app
test -d "$bundle" || { echo '请先运行 bash tools/build_app.sh' >&2; exit 1; }
plist="$bundle/Contents/Info.plist"
test "$(plutil -extract CFBundleIdentifier raw "$plist")" = io.github.jareb1278515513.MomoDesk
version="$(plutil -extract CFBundleShortVersionString raw "$plist")"
arch="$(lipo -archs "$bundle/Contents/MacOS/MomoDesk")"
[[ "$version" =~ ^[0-9]+(\.[0-9]+)*$ && "$arch" =~ ^(arm64|x86_64)$ ]] || {
  echo '无法确认版本或架构' >&2
  exit 1
}
name="MomoDesk-$version-macOS-$arch.zip"
target="release/$name"
if [[ -e "$target" || -L "$target" ]]; then
  echo "已保留现有 ${target}，请先移走旧包再生成。" >&2
  exit 1
fi
codesign --verify --strict --deep "$bundle"
mkdir -p .runtime release
stage="$(mktemp -d "$PWD/.runtime/zip.XXXXXX")"
ditto -c -k --keepParent --norsrc --noextattr --noacl "$bundle" "$stage/$name"
ditto -x -k "$stage/$name" "$stage/unpacked"
copy="$stage/unpacked/MomoDesk.app"
codesign --verify --strict --deep "$copy"
cmp "$bundle/Contents/MacOS/MomoDesk" "$copy/Contents/MacOS/MomoDesk"
"$copy/Contents/MacOS/MomoDesk" --self-check
# 在同一卷上创建硬链接，发布时即便遇到同名文件也不覆盖。
ln "$stage/$name" "$target"
shasum -a 256 "$target"
