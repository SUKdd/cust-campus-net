# -*- coding: utf-8 -*-
"""生成一卡通图标（.ico / .png）。图案为简化二维码，不依赖中文字体。"""

from PIL import Image, ImageDraw

BG = "#0C447C"
FG = "#FFFFFF"


def _draw(size):
    image = Image.new("RGB", (size, size), BG)
    draw = ImageDraw.Draw(image)
    margin = size * 0.125
    span = (size - 2 * margin) / 7.0

    def cell(cx, cy, w=1.0, color=FG):
        x0 = margin + cx * span
        y0 = margin + cy * span
        draw.rectangle([x0, y0, x0 + w * span - 1, y0 + w * span - 1], fill=color)

    for cx, cy in ((0, 0), (4, 0), (0, 4)):
        cell(cx, cy, 3.0)
        cell(cx + 0.75, cy + 0.75, 1.5, color=BG)
    for cx, cy in ((4, 4), (5, 5), (6, 4), (5, 6), (4, 6), (6, 6), (5, 2), (3, 5), (2, 3)):
        cell(cx, cy)
    return image


def build_ico(path, png_path=None):
    sizes = [16, 24, 32, 48, 64, 128, 256]
    base = _draw(256)
    base.save(path, format="ICO", sizes=[(s, s) for s in sizes])
    if png_path:
        base.save(png_path, format="PNG")
    return path


if __name__ == "__main__":
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    print(build_ico(os.path.join(here, "icon.ico"), os.path.join(here, "icon.png")))
