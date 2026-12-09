"""Builds assets/app.ico (exe + window icon) and assets/app_64.png (in-app header logo)
from a square source image. Needs Pillow (dev only):  python tools\\make_icon.py <image.png>"""
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
src = Image.open(sys.argv[1]).convert("RGBA")
alpha = src.getchannel("A")
print("source", src.size, "| transparent corners:", [alpha.getpixel(p) for p in ((0, 0), (src.width - 1, 0))])

# If the corners are opaque black, turn the black backdrop into transparency.
if alpha.getpixel((0, 0)) > 32:
    px = src.load()
    for y in range(src.height):
        for x in range(src.width):
            r, g, b, a = px[x, y]
            m = max(r, g, b)
            if m < 40:  # near-black: fade it out smoothly so edges stay soft
                px[x, y] = (r, g, b, int(a * m / 40))

bbox = src.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
side = max(bbox[2] - bbox[0], bbox[3] - bbox[1])
cx, cy = (bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2
pad = int(side * 0.04)
half = side // 2 + pad
square = src.crop((cx - half, cy - half, cx + half, cy + half))

assets = ROOT / "assets"
square.resize((256, 256), Image.LANCZOS).save(
    assets / "app.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
square.resize((64, 64), Image.LANCZOS).save(assets / "app_64.png")
print("wrote app.ico and app_64.png, content box", bbox)
