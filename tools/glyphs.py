"""从 Fontsource 的 Noto Sans SC 600 WOFF 生成 4 位覆盖率子集。"""
import gzip
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

folder = Path(".runtime/package/files")
chars = sorted(set(
    "0123456789:+%—-_ ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    "演示正在工作本轮完成等待确认意外中断休息一下连接已停止状态未知"
    "请在上处理检查任务暂无进行的正在电脑性能内存电量未读提醒微信邮件信息"
    "屏幕测试红绿蓝亮度帧率项./充池供应用角标"
))
fonts = {}
for subset in ("latin", "chinese-simplified"):
    source = TTFont(folder / f"noto-sans-sc-{subset}-600-normal.woff")
    source.flavor = None
    stream = BytesIO()
    source.save(stream)
    for size in (14, 17, 23):
        font = ImageFont.truetype(BytesIO(stream.getvalue()), size)
        for ch in chars:
            if ord(ch) in source.getBestCmap():
                fonts.setdefault((ch, size), font)
data, records = [], []
for size in (14, 17, 23):
    for ch in chars:
        font = fonts[ch, size]
        width = round(font.getlength(ch))
        image = Image.new("L", (width, size+4))
        ImageDraw.Draw(image).text((0, size+1), ch, font=font, fill=255, anchor="ls")
        pixels = list(image.tobytes()) + [0]
        records.append(f"{{{ord(ch)},{size},{width},{len(data)}}}")
        for i in range(0, len(pixels)-1, 2):
            data.append((pixels[i] & 240) | (pixels[i+1] >> 4))
out = ("struct Glyph { uint16_t code; uint8_t size, width; uint32_t offset; };\n"
       "static const Glyph glyphs[]={\n" + ",\n".join(records) + "};\n"
       "static const uint8_t coverage[]={\n" +
       ",\n".join(",".join(map(str, data[i:i+64])) for i in range(0,len(data),64)) + "};\n")
Path("firmware/assets/glyphs.h.gz").write_bytes(gzip.compress(out.encode(), mtime=0))
print(len(records), "glyphs", len(data), "bytes")
