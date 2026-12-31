# PyInstaller 在运行本文件时提供 SPECPATH、Analysis、PYZ、EXE、COLLECT 和 BUNDLE。
from pathlib import Path
import tomllib

root = Path(SPECPATH).parent
host = root / "host"
source = host / "src" / "momodesk"
version = tomllib.loads((host / "pyproject.toml").read_text())["project"]["version"]
icon = str(source / "MomoDesk.icns")
analysis = Analysis(
    [str(root / "tools" / "app_main.py")],
    pathex=[str(host / "src")],
    datas=[(str(source / "cat.png"), "momodesk")],
    hiddenimports=["serial.tools.list_ports_osx", "websockets.sync.client",
                   "ServiceManagement", "AppKit", "Foundation", "ApplicationServices"],
    excludes=["tkinter", "pytest", "unittest.mock"],
)
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, [], exclude_binaries=True, name="MomoDesk",
          console=False, upx=False, icon=icon, argv_emulation=False)
files = COLLECT(exe, analysis.binaries, analysis.datas, name="MomoDesk", upx=False)
app = BUNDLE(files, name="MomoDesk.app", icon=icon, version=version,
             bundle_identifier="io.github.jareb1278515513.MomoDesk",
             info_plist={"CFBundleDisplayName": "MomoDesk", "CFBundleShortVersionString": version,
                         "LSUIElement": True, "LSMinimumSystemVersion": "13.0",
                         "NSHighResolutionCapable": True, "NSPrincipalClass": "NSApplication"})
