#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 DSHQuant.app 图标：深蓝渐变圆角方块 + 金色上升折线 + 刻度网格。
输出 iconset 目录（含各尺寸 PNG），供 iconutil 转 .icns。"""
from PIL import Image, ImageDraw, ImageFont
import os

OUT = "DSHQuant.app/Contents/Resources/AppIcon.iconset"
os.makedirs(OUT, exist_ok=True)

# 配色
BG_TOP = (18, 32, 74)      # 深蓝上
BG_BOTTOM = (10, 18, 48)   # 深蓝下
GOLD = (255, 190, 66)      # 金色
GOLD_DARK = (210, 150, 40)
GREEN = (64, 220, 130)     # 涨
RED = (245, 90, 100)       # 跌
WHITE = (245, 248, 255)
GRID = (255, 255, 255)


def lerp(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def draw_icon(size):
    """画一个 size x size 的图标（含圆角、渐变、网格、折线、三角）。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 圆角矩形 + 垂直渐变背景
    radius = int(size * 0.22)
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    # 渐变背景
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg)
    for y in range(size):
        t = y / (size - 1)
        bd.line([(0, y), (size, y)], fill=lerp(BG_TOP, BG_BOTTOM, t))
    img.paste(bg, (0, 0), mask)

    # 内阴影/描边
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius,
                        outline=(255, 255, 255, 60), width=max(1, size // 90))

    # 网格线（下方区域，淡）
    grid_top = int(size * 0.30)
    grid_bottom = int(size * 0.82)
    grid_color = (255, 255, 255, 34)
    # 水平网格
    for gy in range(4):
        y = grid_top + int((grid_bottom - grid_top) * gy / 3)
        d.line([(size*0.14, y), (size*0.86, y)], fill=grid_color, width=max(1, size//200))
    # 垂直网格
    for gx in range(6):
        x = size*0.14 + (size*0.72) * gx / 5
        d.line([(x, grid_top), (x, grid_bottom)], fill=grid_color, width=max(1, size//200))

    # 上升折线（金色，带发光感）
    pts_raw = [(0.16, 0.72), (0.26, 0.62), (0.38, 0.66), (0.50, 0.48),
               (0.58, 0.55), (0.70, 0.38), (0.80, 0.44), (0.86, 0.30)]
    pts = [(int(x * size), int(y * size)) for x, y in pts_raw]
    lw = max(2, size // 42)
    # 粗背景线（发光）
    d.line(pts, fill=(255, 190, 66, 90), width=lw * 3, joint="curve")
    # 主线
    d.line(pts, fill=GOLD, width=lw, joint="curve")
    # 端点圆点
    d.ellipse([pts[-1][0]-lw*1.2, pts[-1][1]-lw*1.2, pts[-1][0]+lw*1.2, pts[-1][1]+lw*1.2], fill=GOLD)

    # 上升三角标记（小，绿色，代表信号）
    tx, ty = pts[-1][0] + lw, pts[-1][1] - lw
    tri = [(tx, ty - lw*2.2), (tx + lw*2.2, ty - lw*2.2), (tx + lw*1.1, ty)]
    d.polygon(tri, fill=GREEN)

    return img


def main():
    # macOS 标准图标尺寸
    sizes = [(16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2), (256, 1), (256, 2), (512, 1), (512, 2)]
    for base, scale in sizes:
        px = base * scale
        name = f"icon_{base}x{base}"
        if scale == 2:
            name += "@2x"
        img = draw_icon(px)
        img.save(os.path.join(OUT, name + ".png"))
        print(f"  生成 {name}.png ({px}x{px})")
    print("图标集完成:", OUT)


if __name__ == "__main__":
    main()
