"""Build a bounded read-only RGB565 pack or the built-in type atlas."""
import json
from pathlib import Path
import struct
import sys
from PIL import Image, ImageDraw, ImageFont


def font(path):
    face = ImageFont.truetype(path, 19)
    out = bytearray()
    for code in range(32, 127):
        glyph = Image.new("L", (24, 24))
        ImageDraw.Draw(glyph).text((1, 0), chr(code), font=face, fill=255)
        out.append(round(face.getlength(chr(code))))
        pixels = glyph.tobytes()
        for i in range(0, len(pixels), 4):
            out.append(sum((pixels[i+j] >> 6) << (2*j) for j in range(4)))
    return out


def pack():
    profile = json.loads(Path("campus/profile.json").read_text())
    name = profile["name"].encode("ascii")
    if len(name) > 40 or not name.isascii():
        raise ValueError("invalid name")
    data = bytearray(name.ljust(42, b"\0"))
    for key, size in [("logo", (128, 128)), ("photo", (448, 333))]:
        with Image.open(profile[key]) as src:
            if src.format != "PNG" or max(src.size) > 4096:
                raise ValueError("invalid artwork")
            img = src.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
            white = Image.new("RGB", size, "white")
            white.paste(img, mask=img.getchannel("A"))
            for r, g, b in struct.iter_unpack("BBB", white.tobytes()):
                data.extend(struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3))
    return struct.pack("<4sI", b"ART1", sum(data)) + data


if len(sys.argv) == 3:
    Path(sys.argv[1]).write_bytes(font(sys.argv[2]))
else:
    try:
        data = pack()
    except (OSError, ValueError, KeyError, Image.DecompressionBombError) as exc:
        print("Using neutral welcome.", exc)
        data = b""
    Path(sys.argv[1]).write_bytes(data)
