"""从已构建的菜单栏应用生成拖放式 DMG，挂载验收后才发布。"""
from hashlib import sha256
import os
from pathlib import Path
import plistlib
import re
import subprocess
from tempfile import TemporaryDirectory

import AppKit as kit
import dmgbuild
from ds_store import DSStore
from Foundation import NSString

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "host/dist/MomoDesk.app"
ASSETS = ROOT / "host/src/momodesk"
SIZE = (620, 350)
POSITIONS = {APP.name: (151, 181), "Applications": (469, 181)}


def background(path, scale, version):
    """在构建目录绘制普通和 Retina 两种分辨率的安装指引。"""
    w, h = SIZE
    bitmap = kit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, w*scale, h*scale, 8, 4, True, False, kit.NSDeviceRGBColorSpace, 0, 0)
    bitmap.setSize_(SIZE)
    ctx = kit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(bitmap)

    def color(code):
        return kit.NSColor.colorWithSRGBRed_green_blue_alpha_(
            (code >> 16)/255, ((code >> 8) & 255)/255, (code & 255)/255, 1)

    def text(label, y, font, ink):
        string = NSString.stringWithString_(label)
        attrs = {kit.NSFontAttributeName: font, kit.NSForegroundColorAttributeName: color(ink)}
        width = string.sizeWithAttributes_(attrs).width
        string.drawAtPoint_withAttributes_((round((w-width)/2), y), attrs)

    def block(x, y, width, height, ink):
        color(ink).setFill()
        kit.NSRectFill(((x, y), (width, height)))

    kit.NSGraphicsContext.saveGraphicsState()
    try:
        kit.NSGraphicsContext.setCurrentContext_(ctx)
        gradient = kit.NSGradient.alloc().initWithStartingColor_endingColor_(
            color(0xE4E8FF), color(0xFAF8FF))
        gradient.drawInRect_angle_(((0, 0), SIZE), 90)
        text("MomoDesk", 278, kit.NSFont.boldSystemFontOfSize_(31), 0x28233F)
        text("将左侧的桌宠拖到右侧的「应用程序」", 249, kit.NSFont.systemFontOfSize_(15), 0x575373)
        text(f"默默桌宠   ·   v{version}", 21, kit.NSFont.systemFontOfSize_(13), 0x656582)
        # 坐标原点在左下角。箭头对齐 Finder 两个图标的中心。
        for i in range(4):
            block(274+10*i, 165, 6, 8, (0xCDC8EF, 0xB1A7EF, 0x9485E0, 0x7360CA)[i])
        block(314, 165, 28, 8, 0x5747B0)
        for i in range(4):
            for side in (-1, 1):
                block(340-4*i, 166+side*4*i, 6, 6, 0x5747B0)
        for x, y, step, ink in ((61, 284, 3, 0xAB9AEF), (88, 305, 2, 0xFFA85E),
                                (545, 285, 3, 0xFFAB60), (574, 261, 2, 0x9C92DE),
                                (44, 63, 2, 0x9992D9), (68, 37, 3, 0xFFA65C),
                                (503, 39, 2, 0x9B91D4)):
            block(x-2*step, y, 5*step, step, ink)
            block(x, y-2*step, step, 5*step, ink)
        cat = kit.NSImage.alloc().initWithContentsOfFile_(str(ASSETS / "cat.png"))
        ctx.setImageInterpolation_(kit.NSImageInterpolationNone)
        cat.drawInRect_(((518, -10), (80, 64)))
        ctx.flushGraphics()
    finally:
        kit.NSGraphicsContext.restoreGraphicsState()
    path.write_bytes(bytes(bitmap.representationUsingType_properties_(kit.NSBitmapImageFileTypePNG, {})))


def check_app(bundle):
    subprocess.run(["codesign", "--verify", "--strict", "--deep", bundle], check=True)


def contents(bundle):
    # PyInstaller 在 Frameworks 与 Resources 之间建相对链接，逐个比较，避免跟随目录链接。
    files = {}
    for entry in bundle.rglob("*"):
        name = entry.relative_to(bundle)
        if entry.is_symlink():
            files[name] = entry.readlink()
        elif entry.is_file():
            files[name] = sha256(entry.read_bytes()).digest()
    return files


def check_image(image, mount):
    subprocess.run(["hdiutil", "verify", "-quiet", image], check=True)
    mount.mkdir()
    copy = mount.parent/"Applications"/APP.name
    subprocess.run(["hdiutil", "attach", "-quiet", "-readonly", "-nobrowse",
                    "-noautoopen", "-mountpoint", mount, image], check=True)
    try:
        visible = {p.name for p in mount.iterdir() if not p.name.startswith(".")}
        if visible != set(POSITIONS) or (mount/"Applications").readlink() != Path("/Applications"):
            raise ValueError("镜像内容或应用程序快捷方式不符")
        with DSStore.open(str(mount/".DS_Store"), "r") as layout:
            for name, position in POSITIONS.items():
                if tuple(layout[name]["Iloc"]) != position:
                    raise ValueError("图标位置不符")
            if layout["."]["icvp"]["backgroundType"] != 2 or not (mount/".background.tiff").is_file():
                raise ValueError("未找到安装背景")
        check_app(mount/APP.name)
        subprocess.run(["ditto", mount/APP.name, copy], check=True)
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", mount], check=True)
    check_app(copy)
    if contents(APP) != contents(copy):
        raise ValueError("从镜像复制出的文件或符号链接与原应用不一致")
    subprocess.run([copy/"Contents/MacOS/MomoDesk", "--self-check"], check=True, timeout=30)


def main():
    if not APP.is_dir():
        raise SystemExit("请先运行 bash tools/build_app.sh")
    info = plistlib.loads((APP/"Contents/Info.plist").read_bytes())
    version = info["CFBundleShortVersionString"]
    arch = subprocess.check_output(["lipo", "-archs", APP/"Contents/MacOS/MomoDesk"], text=True).strip()
    if (info["CFBundleIdentifier"] != "io.github.jareb1278515513.MomoDesk"
            or not re.fullmatch(r"[0-9]+(\.[0-9]+)*", version) or arch not in ("arm64", "x86_64")):
        raise SystemExit("请检查应用标识、版本和架构")
    target = ROOT / "release" / f"MomoDesk-{version}-macOS-{arch}.dmg"
    if target.exists() or target.is_symlink():
        raise SystemExit(f"已保留现有 {target.relative_to(ROOT)}，请先移走旧包再生成。")
    check_app(APP)
    target.parent.mkdir(exist_ok=True)
    (ROOT/".runtime").mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="dmg.", dir=ROOT/".runtime") as folder:
        stage = Path(folder)
        image = stage / target.name
        background(stage/"install.png", 1, version)
        background(stage/"install@2x.png", 2, version)
        dmgbuild.build_dmg(str(image), "MomoDesk", settings={
            "format": "UDZO", "files": [str(APP)], "symlinks": {"Applications": "/Applications"},
            "icon": str(ASSETS/"MomoDesk.icns"), "background": str(stage/"install.png"),
            "window_rect": ((180, 130), SIZE), "icon_locations": POSITIONS,
            "icon_size": 104, "text_size": 14,
        })
        check_image(image, stage/"mounted")
        os.link(image, target)  # 不替换同名文件。
    print(sha256(target.read_bytes()).hexdigest(), target.relative_to(ROOT))


if __name__ == "__main__":
    main()
