"""备份用户指定的 16 MiB ESP32-S3。只读 Flash，分块读取后与芯片整片校验值比对。
运行方式见 README。备份可能包含私人数据，切勿提交。
"""
import argparse
import hashlib
import os
from pathlib import Path
import time

import esptool
import serial

SIZE = 16 * 1024 * 1024
CHUNK = 256 * 1024


def backup(port, output):
    image = bytearray()
    identity = None
    for attempt in range(10):
        esp = None
        try:
            esp = esptool.detect_chip(port)
            if esp.CHIP_NAME != "ESP32-S3":
                raise RuntimeError("目标芯片型号不符")
            if identity is None:
                identity = esp.read_mac()
            if esp.read_mac() != identity:
                raise RuntimeError("设备已更换")
            esp = esp.run_stub()
            if attempt < 6:
                esp.change_baud(460800 if attempt < 3 else 230400)
            if esp.flash_id() >> 16 & 255 != 24:
                raise RuntimeError("Flash 不是 16 MiB")
            while len(image) < SIZE:
                block = esp.read_flash(len(image), CHUNK)
                if len(block) != CHUNK:
                    raise OSError("读取不完整")
                image.extend(block)
                print(f"已读取 {len(image) // 1024} KiB", flush=True)
            if esp.flash_md5sum(0, SIZE) != hashlib.md5(image).hexdigest():
                raise RuntimeError("整片校验失败，禁止烧录")
            break
        except (esptool.FatalError, serial.SerialException, OSError):
            print("串口异常，重试当前分块", flush=True)
            time.sleep(0.5)
        finally:
            if esp is not None:
                try:
                    esp.hard_reset()
                finally:
                    esp._port.close()
    else:
        raise RuntimeError("备份失败，禁止烧录")
    with output.open("xb") as f:
        f.write(image)
        f.flush()
        os.fsync(f.fileno())
    if output.read_bytes() != image:
        raise RuntimeError("备份回读失败")
    digest = hashlib.sha256(image).hexdigest()
    output.with_suffix(".sha256").write_text(f"{digest}  {output.name}\n")
    print("整片 Flash 与本机文件校验通过", digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    root = Path("captures")
    root.mkdir(exist_ok=True)
    if not args.name.isalnum():
        parser.error("备份名称仅限字母和数字")
    backup(args.port, root / f"{args.name}.bin")
