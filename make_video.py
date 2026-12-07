#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Astral Age Sprint —— 程序化生成竖屏视频 video.mp4
720x1280 / 24fps / 32 秒 / 8 镜 x 4 秒，H.264 + AAC，yuv420p，faststart。
全部原创程序化绘制（PIL + numpy + 标准库 + ffmpeg 子进程），无外部素材。
固定随机种子，保证可复现。
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# ---------------- 基本参数 ----------------
W, H = 720, 1280
FPS = 24
SHOT_DUR = 4.0
N_SHOTS = 8
DUR = SHOT_DUR * N_SHOTS          # 32 秒
N_FRAMES = int(FPS * DUR)         # 768 帧
SEED = 1987                       # 固定种子（80s New Age 致敬）
BG_W, BG_H = 832, 1478            # 背景预渲染尺寸（大于画面，供慢推镜裁切）

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_MP4 = os.path.join(HERE, "video.mp4")
TMP_WAV = os.path.join(HERE, "_audio_tmp.wav")

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

# 配色：深靛/紫星云 + 品红青铬色 + 金符文
INDIGO_TOP = (10, 5, 32)
INDIGO_BOT = (38, 12, 74)
MAGENTA = (255, 46, 166)
CYAN = (0, 229, 255)
GOLD = (255, 215, 106)
VIOLET = (124, 77, 255)
WHITE = (255, 255, 255)

rng = np.random.RandomState(SEED)


def font(size, serif=False):
    return ImageFont.truetype(FONT_SERIF if serif else FONT_BOLD, size)


def lerp(a, b, t):
    return a + (b - a) * t


def clamp01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ease_out(t):
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_inout(t):
    t = clamp01(t)
    return t * t * (3.0 - 2.0 * t)


# ---------------- 渐变与星云 ----------------
def vgrad(w, h, stops):
    """stops: [(pos0..1, (r,g,b)), ...] -> PIL RGB 图"""
    ys = np.linspace(0.0, 1.0, h)
    arr = np.zeros((h, w, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        m = (ys >= p0) & (ys <= p1)
        if not m.any():
            continue
        t = (ys[m] - p0) / max(p1 - p0, 1e-6)
        for ch in range(3):
            arr[m, :, ch] = c0[ch] + (c1[ch] - c0[ch]) * t[:, None]
    arr[ys < stops[0][0]] = stops[0][1]
    arr[ys > stops[-1][0]] = stops[-1][1]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def hgrad(w, h, stops):
    img = vgrad(h, w, stops).rotate(-90, expand=True)
    return img.resize((w, h))


def nebula_bg(w, h, palette, seed_off=0, top=INDIGO_TOP, bot=INDIGO_BOT, blobs=26):
    """深空渐变 + 模糊星云团（screen 混合），返回 RGB 图"""
    r = np.random.RandomState(SEED + seed_off)
    base = vgrad(w, h, [(0.0, top), (0.55, (22, 10, 56)), (1.0, bot)])
    layer = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(blobs):
        cx, cy = r.randint(-w // 4, w + w // 4), r.randint(-h // 6, h + h // 6)
        rad = r.randint(w // 5, w // 2)
        col = palette[r.randint(0, len(palette))]
        dim = tuple(int(c * r.uniform(0.10, 0.30)) for c in col)
        d.ellipse([cx - rad, cy - rad * 0.62, cx + rad, cy + rad * 0.62], fill=dim)
    layer = layer.filter(ImageFilter.GaussianBlur(46))
    out = ImageChops.screen(base, layer)
    # 第二层更亮的星云核
    layer2 = Image.new("RGB", (w, h), (0, 0, 0))
    d2 = ImageDraw.Draw(layer2)
    for _ in range(10):
        cx, cy = r.randint(0, w), r.randint(0, h)
        rad = r.randint(w // 9, w // 4)
        col = palette[r.randint(0, len(palette))]
        dim = tuple(int(c * r.uniform(0.16, 0.38)) for c in col)
        d2.ellipse([cx - rad, cy - rad * 0.6, cx + rad, cy + rad * 0.6], fill=dim)
    layer2 = layer2.filter(ImageFilter.GaussianBlur(30))
    return ImageChops.screen(out, layer2)


def star_layer(w, h, n, seed_off, max_r=2.2, sparkle=10):
    """透明星点层（视差用）"""
    r = np.random.RandomState(SEED + 500 + seed_off)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cols = [WHITE, WHITE, (190, 240, 255), (255, 200, 240), (255, 240, 200)]
    for _ in range(n):
        x, y = r.uniform(0, w), r.uniform(0, h)
        rad = r.uniform(0.6, max_r)
        c = cols[r.randint(0, len(cols))]
        a = int(r.uniform(120, 255))
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=c + (a,))
    for _ in range(sparkle):
        x, y = r.uniform(30, w - 30), r.uniform(30, h - 30)
        L = r.uniform(7, 15)
        c = cols[r.randint(0, len(cols))]
        d.line([x - L, y, x + L, y], fill=c + (200,), width=2)
        d.line([x, y - L, x, y + L], fill=c + (200,), width=2)
        d.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=c + (255,))
    return img


def glow_dot(size, color, power=1.0):
    """径向辉光圆点（RGBA），供法杖水晶/星核/眼睛复用"""
    yy, xx = np.mgrid[0:size, 0:size]
    c = size / 2.0
    dist = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / c
    alpha = np.clip(1.0 - dist, 0, 1) ** 2.2
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = color
    arr[..., 3] = (alpha * 255 * power).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def paste_center(base, sprite, cx, cy):
    base.alpha_composite(sprite, (int(cx - sprite.width / 2), int(cy - sprite.height / 2)))


# ---------------- 铬字 ----------------
def chrome_gradient(w, h):
    """经典 80s 铬色竖向渐变：白-青-深蓝-品红-白"""
    return vgrad(w, h, [
        (0.00, (255, 255, 255)),
        (0.28, (170, 240, 255)),
        (0.47, (30, 90, 200)),
        (0.52, (16, 20, 70)),
        (0.60, (255, 90, 200)),
        (0.82, (255, 210, 240)),
        (1.00, (255, 255, 255)),
    ])


def tracked_width(text, fnt, tracking):
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    total = 0.0
    for ch in text:
        total += d.textlength(ch, font=fnt) + tracking
    return total - tracking if text else 0.0


def draw_chrome_text(base, text, cx, cy, size, tracking=None, serif=True, glow=True):
    """在 base(RGBA) 上以 (cx,cy) 为中心画铬字：辉光 + 深描边 + 铬渐变填充"""
    fnt = font(size, serif=serif)
    if tracking is None:
        tracking = max(2, size // 9)
    tw = tracked_width(text, fnt, tracking)
    pad = size // 2 + 8
    mw, mh = int(tw + pad * 2), int(size * 1.7 + pad * 2)
    mask = Image.new("L", (mw, mh), 0)
    md = ImageDraw.Draw(mask)
    x = pad
    y = pad + size * 0.12
    for ch in text:
        md.text((x, y), ch, font=fnt, fill=255)
        x += md.textlength(ch, font=fnt) + tracking
    grad = chrome_gradient(mw, mh).convert("RGBA")
    grad.putalpha(mask)
    # 深色描边：膨胀 mask 后垫底
    outline = Image.new("RGBA", (mw, mh), (8, 4, 26, 255))
    om = mask.filter(ImageFilter.MaxFilter(9))
    outline.putalpha(om)
    ox, oy = int(cx - mw / 2), int(cy - mh / 2)
    if glow:
        glow_img = Image.new("RGBA", (mw, mh), (0, 0, 0, 0))
        g = Image.new("RGBA", (mw, mh), (120, 80, 255, 0))
        g.putalpha(mask.point(lambda v: int(v * 0.85)))
        glow_img.alpha_composite(g.filter(ImageFilter.GaussianBlur(14)))
        base.alpha_composite(glow_img, (ox, oy))
    base.alpha_composite(outline, (ox, oy))
    base.alpha_composite(grad, (ox, oy))
    return tw


# ---------------- 暗角与颗粒 ----------------
def make_vignette(w, h, strength=0.42):
    yy, xx = np.mgrid[0:h, 0:w]
    dx = (xx - w / 2) / (w / 2)
    dy = (yy - h / 2) / (h / 2)
    dist = np.sqrt(dx * dx * 0.55 + dy * dy)
    v = 1.0 - strength * np.clip(dist - 0.55, 0, 1) ** 1.6
    return v.astype(np.float32)


VIGNETTE = make_vignette(W, H)
GRAIN_PLATES = []
for i in range(4):
    r = np.random.RandomState(SEED + 900 + i)
    GRAIN_PLATES.append(r.normal(0, 5.2, (H, W, 1)).astype(np.float32))


def finish_frame(img_rgba, frame_idx):
    """颗粒 + 暗角，返回 RGB 图"""
    arr = np.asarray(img_rgba.convert("RGB")).astype(np.float32)
    arr *= VIGNETTE[:, :, None]
    arr += GRAIN_PLATES[frame_idx % 4]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


# ---------------- 旅者精灵 ----------------
def _shade_polygon(img, pts, top_col, bot_col):
    """多边形内竖向渐变填充"""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1, y0, y1 = int(min(xs)), int(max(xs)) + 1, int(min(ys)), int(max(ys)) + 1
    grad = vgrad(x1 - x0, y1 - y0, [(0.0, top_col), (1.0, bot_col)]).convert("RGBA")
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    md = ImageDraw.Draw(mask)
    md.polygon([(x - x0, y - y0) for x, y in pts], fill=255)
    grad.putalpha(mask)
    img.alpha_composite(grad, (x0, y0))


def make_traveler(arm_raised=False):
    """
    旅者全身精灵（420x620，RGBA）：深紫斗篷、金边兜帽、发光青眼、水晶法杖。
    arm_raised=True 时左臂抬起（第 2 镜施法姿态）。
    """
    SW, SH = 420, 620
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = 200

    # 法杖（先画，在身体右侧后方）
    staff_x = 348
    d.line([staff_x, 210, staff_x + 6, 585], fill=(120, 84, 30, 255), width=9)
    d.line([staff_x, 210, staff_x + 6, 585], fill=(210, 160, 70, 255), width=4)
    # 法杖水晶（青色菱形 + 辉光在合成阶段叠加，这里画本体）
    cry = [(staff_x, 118), (staff_x + 26, 168), (staff_x, 218), (staff_x - 26, 168)]
    d.polygon(cry, fill=(90, 230, 255, 255))
    d.polygon([(staff_x, 118), (staff_x + 26, 168), (staff_x, 168)], fill=(200, 250, 255, 255))
    d.polygon([(staff_x, 168), (staff_x - 26, 168), (staff_x, 218)], fill=(30, 160, 220, 255))
    d.line([staff_x, 118, staff_x, 218], fill=(255, 255, 255, 255), width=3)
    d.polygon([(staff_x, 150), (staff_x + 10, 168), (staff_x, 186), (staff_x - 10, 168)],
              fill=(255, 90, 200, 255))

    # 斗篷主体：肩部收窄、下摆张开
    cloak = [(cx - 78, 190), (cx + 78, 190), (cx + 118, 330),
             (cx + 168, 600), (cx - 168, 600), (cx - 118, 330)]
    _shade_polygon(img, cloak, (66, 32, 120), (22, 10, 52))
    d = ImageDraw.Draw(img)
    # 斗篷左右阴影面
    _shade_polygon(img, [(cx - 78, 190), (cx - 20, 200), (cx - 60, 600), (cx - 168, 600), (cx - 118, 330)],
                   (44, 20, 88), (14, 6, 36))
    _shade_polygon(img, [(cx + 78, 190), (cx + 20, 200), (cx + 60, 600), (cx + 168, 600), (cx + 118, 330)],
                   (86, 42, 148), (30, 14, 66))
    d = ImageDraw.Draw(img)
    # 内袍 V 形开口（深色）+ 金边
    _shade_polygon(img, [(cx - 42, 205), (cx + 42, 205), (cx + 26, 600), (cx - 26, 600)],
                   (26, 12, 58), (10, 5, 28))
    d = ImageDraw.Draw(img)
    d.line([cx - 42, 205, cx - 26, 600], fill=GOLD + (255,), width=5)
    d.line([cx + 42, 205, cx + 26, 600], fill=GOLD + (255,), width=5)
    # 腰带与胸前水晶坠
    d.rectangle([cx - 40, 330, cx + 40, 352], fill=(150, 105, 35, 255))
    d.rectangle([cx - 40, 330, cx + 40, 338], fill=GOLD + (255,))
    d.polygon([(cx, 232), (cx + 15, 256), (cx, 280), (cx - 15, 256)], fill=(90, 230, 255, 255))
    d.polygon([(cx, 232), (cx + 15, 256), (cx, 256)], fill=(210, 250, 255, 255))
    # 下摆金边
    d.line([cx - 168, 598, cx + 168, 598], fill=GOLD + (255,), width=6)
    # 斗篷侧缘铬光（左青右品红，80s 轮廓光）
    d.line([cx - 78, 192, cx - 118, 330, cx - 168, 598], fill=(0, 229, 255, 220), width=5)
    d.line([cx + 78, 192, cx + 118, 330, cx + 168, 598], fill=(255, 46, 166, 220), width=5)

    # 手臂：右臂垂下握杖；左臂按姿态
    if arm_raised:
        # 左臂抬起指向左上
        _shade_polygon(img, [(cx - 70, 210), (cx - 128, 150), (cx - 104, 118), (cx - 46, 196)],
                       (66, 32, 120), (30, 14, 66))
        d = ImageDraw.Draw(img)
        d.ellipse([cx - 142, 96, cx - 104, 134], fill=(238, 205, 170, 255))  # 手
        d.line([cx - 104, 118, cx - 46, 196], fill=GOLD + (255,), width=4)
    else:
        _shade_polygon(img, [(cx - 78, 205), (cx - 112, 330), (cx - 88, 345), (cx - 56, 230)],
                       (52, 26, 100), (24, 11, 54))
        d = ImageDraw.Draw(img)
        d.ellipse([cx - 104, 330, cx - 78, 360], fill=(238, 205, 170, 255))
    # 右手握杖
    d.ellipse([staff_x - 16, 330, staff_x + 16, 362], fill=(238, 205, 170, 255))

    # 兜帽：外罩 + 金边 + 面部暗影 + 青眼
    hood = [(cx - 92, 210), (cx - 96, 120), (cx - 60, 52), (cx, 30),
            (cx + 60, 52), (cx + 96, 120), (cx + 92, 210),
            (cx + 58, 196), (cx + 62, 118), (cx + 40, 72), (cx, 60),
            (cx - 40, 72), (cx - 62, 118), (cx - 58, 196)]
    _shade_polygon(img, hood, (92, 46, 162), (44, 20, 92))
    d = ImageDraw.Draw(img)
    # 面部暗影
    d.ellipse([cx - 56, 66, cx + 56, 200], fill=(8, 4, 20, 255))
    # 兜帽金边（内圈弧）
    d.arc([cx - 70, 52, cx + 70, 208], start=180, end=360, fill=GOLD + (255,), width=7)
    d.arc([cx - 84, 44, cx + 84, 216], start=190, end=350, fill=(255, 240, 190, 255), width=3)
    # 发光青眼
    for ex in (cx - 26, cx + 26):
        d.ellipse([ex - 13, 122, ex + 13, 140], fill=(0, 180, 220, 120))
        d.ellipse([ex - 7, 126, ex + 7, 137], fill=(160, 250, 255, 255))
    # 兜帽尖
    d.polygon([(cx - 18, 44), (cx + 4, 8), (cx + 26, 40)], fill=(92, 46, 162, 255))
    return img


def make_traveler_bust():
    """近景半身（720x720）：大兜帽、发光双眼、肩部斗篷、法杖水晶入画一角"""
    S = 720
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = 330
    # 法杖水晶（右上角入画）
    sx = 640
    d.line([sx, 250, sx + 8, 720], fill=(210, 160, 70, 255), width=12)
    d.polygon([(sx, 90), (sx + 52, 190), (sx, 290), (sx - 52, 190)], fill=(90, 230, 255, 255))
    d.polygon([(sx, 90), (sx + 52, 190), (sx, 190)], fill=(200, 250, 255, 255))
    d.polygon([(sx, 190), (sx - 52, 190), (sx, 290)], fill=(30, 160, 220, 255))
    d.polygon([(sx, 152), (sx + 20, 190), (sx, 228), (sx - 20, 190)], fill=(255, 90, 200, 255))
    # 肩部斗篷
    _shade_polygon(img, [(cx - 300, 720), (cx - 260, 470), (cx - 120, 400),
                         (cx + 120, 400), (cx + 260, 470), (cx + 300, 720)],
                   (66, 32, 120), (22, 10, 52))
    d = ImageDraw.Draw(img)
    d.line([cx - 300, 718, cx - 260, 470], fill=(0, 229, 255, 220), width=7)
    d.line([cx + 300, 718, cx + 260, 470], fill=(255, 46, 166, 220), width=7)
    # 内袍 V + 金边 + 胸坠
    _shade_polygon(img, [(cx - 90, 430), (cx + 90, 430), (cx + 55, 720), (cx - 55, 720)],
                   (26, 12, 58), (10, 5, 28))
    d = ImageDraw.Draw(img)
    d.line([cx - 90, 430, cx - 55, 720], fill=GOLD + (255,), width=8)
    d.line([cx + 90, 430, cx + 55, 720], fill=GOLD + (255,), width=8)
    d.polygon([(cx, 470), (cx + 30, 516), (cx, 562), (cx - 30, 516)], fill=(90, 230, 255, 255))
    d.polygon([(cx, 470), (cx + 30, 516), (cx, 516)], fill=(210, 250, 255, 255))
    # 大兜帽
    hood = [(cx - 210, 470), (cx - 222, 250), (cx - 140, 110), (cx, 60),
            (cx + 140, 110), (cx + 222, 250), (cx + 210, 470),
            (cx + 132, 440), (cx + 140, 240), (cx + 88, 140), (cx, 118),
            (cx - 88, 140), (cx - 140, 240), (cx - 132, 440)]
    _shade_polygon(img, hood, (92, 46, 162), (44, 20, 92))
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 128, 128, cx + 128, 452], fill=(8, 4, 20, 255))
    d.arc([cx - 158, 104, cx + 158, 466], start=180, end=360, fill=GOLD + (255,), width=13)
    d.arc([cx - 188, 88, cx + 188, 482], start=190, end=350, fill=(255, 240, 190, 255), width=5)
    for ex in (cx - 58, cx + 58):
        d.ellipse([ex - 30, 262, ex + 30, 302], fill=(0, 180, 220, 120))
        d.ellipse([ex - 16, 272, ex + 16, 294], fill=(170, 252, 255, 255))
    d.polygon([(cx - 40, 92), (cx + 8, 14), (cx + 58, 84)], fill=(92, 46, 162, 255))
    return img


TRAVELER = make_traveler(arm_raised=False)
TRAVELER_ARM = make_traveler(arm_raised=True)
TRAVELER_BUST = make_traveler_bust()
GLOW_CYAN = glow_dot(220, CYAN)
GLOW_MAGENTA = glow_dot(260, MAGENTA)
GLOW_GOLD = glow_dot(300, GOLD)
GLOW_WHITE = glow_dot(240, WHITE)


_SCALED_CACHE = {}


def scaled(sprite, h):
    key = (id(sprite), h)
    if key not in _SCALED_CACHE:
        w = max(1, int(sprite.width * h / sprite.height))
        _SCALED_CACHE[key] = sprite.resize((w, h), Image.LANCZOS)
    return _SCALED_CACHE[key]


_GLOW_CACHE = {}


def glow_sized(glow, s, alpha_scale=1.0):
    key = (id(glow), s, round(alpha_scale, 2))
    if key not in _GLOW_CACHE:
        g = glow.resize((s, s), Image.LANCZOS)
        if alpha_scale != 1.0:
            g.putalpha(g.getchannel("A").point(lambda v: int(v * alpha_scale)))
        _GLOW_CACHE[key] = g
    return _GLOW_CACHE[key]


# ---------------- 符文环 / 水晶 ----------------
def draw_rune_ring(base, cx, cy, radius, angle_deg, color=GOLD, width=5, glyphs=18,
                   alpha=255, inner=True):
    """金色符文法阵：外圈刻度符文 + 内圈，整体旋转"""
    S = int(radius * 2 + 80)
    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(ring)
    c = S / 2
    col = color + (alpha,)
    d.ellipse([c - radius, c - radius, c + radius, c + radius], outline=col, width=width)
    if inner:
        r2 = radius * 0.82
        d.ellipse([c - r2, c - r2, c + r2, c + r2], outline=col, width=max(2, width - 2))
    for i in range(glyphs):
        a = math.radians(angle_deg + i * 360.0 / glyphs)
        r_in, r_out = radius * 0.86, radius * 0.97
        x1, y1 = c + r_in * math.cos(a), c + r_in * math.sin(a)
        x2, y2 = c + r_out * math.cos(a), c + r_out * math.sin(a)
        d.line([x1, y1, x2, y2], fill=col, width=width)
        # 小符文点/横杠（交替样式，纯几何原创）
        mx, my = c + radius * 0.915 * math.cos(a), c + radius * 0.915 * math.sin(a)
        if i % 3 == 0:
            d.ellipse([mx - 5, my - 5, mx + 5, my + 5], fill=col)
        elif i % 3 == 1:
            px, py = -math.sin(a), math.cos(a)
            d.line([mx - 7 * px, my - 7 * py, mx + 7 * px, my + 7 * py], fill=col, width=width)
    base.alpha_composite(ring, (int(cx - c), int(cy - c)))


def draw_crystal(base, cx, base_y, h, wdt, hue="cyan", tilt=0.0):
    """水晶方尖碑/碎片：多面渐变 + 高光棱线"""
    palettes = {
        "cyan": ((140, 240, 255), (20, 140, 210), (10, 60, 130)),
        "violet": ((205, 170, 255), (110, 60, 210), (50, 20, 110)),
        "magenta": ((255, 170, 230), (210, 60, 170), (110, 20, 90)),
        "gold": ((255, 240, 180), (220, 160, 60), (130, 80, 20)),
    }
    lt, md, dk = palettes[hue]
    S = int(wdt * 2 + 40)
    img = Image.new("RGBA", (S, int(h + 40)), (0, 0, 0, 0))
    c = S / 2
    tip = (c, 8)
    left = (c - wdt / 2, h * 0.30)
    right = (c + wdt / 2, h * 0.30)
    bl = (c - wdt * 0.36, h)
    br = (c + wdt * 0.36, h)
    _shade_polygon(img, [tip, right, br, (c, h * 0.55)], lt, md)
    _shade_polygon(img, [tip, (c, h * 0.55), bl, left], md, dk)
    d = ImageDraw.Draw(img)
    d.line([tip, (c, h * 0.55)], fill=(255, 255, 255, 230), width=3)
    d.line([left, right], fill=(255, 255, 255, 160), width=2)
    if tilt:
        img = img.rotate(tilt, resample=Image.BICUBIC, expand=True)
    base.alpha_composite(img, (int(cx - img.width / 2), int(base_y - img.height + 20)))


# 背光剪影版旅者（第 8 镜逆光行走）
def _darken(sprite, f=0.42):
    arr = np.asarray(sprite).astype(np.float32)
    arr[..., :3] *= f
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


TRAVELER_DARK = _darken(TRAVELER)


def crop_zoom(img, zoom, dx=0.0, dy=0.0, resample=Image.LANCZOS):
    """从大图按 zoom 裁切并缩放到画面尺寸（慢推镜 + 漂移）"""
    w, h = img.size
    cw, ch = w / zoom, h / zoom
    cx = w / 2 + dx * w
    cy = h / 2 + dy * h
    x0 = min(max(cx - cw / 2, 0), w - cw)
    y0 = min(max(cy - ch / 2, 0), h - ch)
    return img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), resample)


def base_frame(bg, stars_a, stars_b, t, zoom_max=1.08, drift=0.012):
    """背景慢推 + 双层星野视差，返回 RGBA 画面"""
    p = ease_inout(t / SHOT_DUR)
    zoom = lerp(1.0, zoom_max, p)
    frame = crop_zoom(bg, zoom, dx=drift * (p - 0.5), dy=-drift * 0.6 * (p - 0.5)).convert("RGBA")
    sa = crop_zoom(stars_a, lerp(1.0, zoom_max * 0.99, p), dx=drift * 1.7 * (p - 0.5),
                   resample=Image.BILINEAR)
    sb = crop_zoom(stars_b, lerp(1.0, zoom_max * 1.03, p), dx=-drift * 2.3 * (p - 0.5),
                   dy=drift * (p - 0.5), resample=Image.BILINEAR)
    frame.alpha_composite(sa)
    frame.alpha_composite(sb)
    return frame, zoom


def text_fade(frame, text, cx, cy, size, t, delay=0.25, serif=True):
    """铬字淡入 + 微升"""
    a = ease_out((t - delay) / 0.7)
    if a <= 0:
        return
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_chrome_text(layer, text, cx, cy - (1 - a) * 22, size, serif=serif)
    if a < 1:
        alpha = layer.getchannel("A").point(lambda v: int(v * a))
        layer.putalpha(alpha)
    frame.alpha_composite(layer)


def staff_glow(frame, cx, cy, t, size=150):
    s = int(size * (1 + 0.10 * math.sin(t * 3.1)))
    paste_center(frame, glow_sized(GLOW_CYAN, s), cx, cy)


# ---------------- 各镜背景 ----------------
def bg_shot1():
    """铬环行星地平线"""
    bg = nebula_bg(BG_W, BG_H, [MAGENTA, CYAN, VIOLET], seed_off=11)
    # 行星：大圆 + 柔和色带 + 边缘暗角（球面感）+ 顶部铬光
    pcx, pcy, pr = BG_W // 2, int(BG_H * 0.94), 740
    planet = Image.new("RGBA", (BG_W, BG_H), (0, 0, 0, 0))
    grad = vgrad(BG_W, BG_H, [(0.30, (120, 240, 255)), (0.45, (90, 60, 200)),
                               (0.58, (200, 60, 180)), (0.72, (40, 16, 90)), (1.0, (12, 6, 34))])
    mask = Image.new("L", (BG_W, BG_H), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([pcx - pr, pcy - pr, pcx + pr, pcy + pr], fill=255)
    grad = grad.convert("RGBA")
    grad.putalpha(mask)
    planet.alpha_composite(grad)
    pd = ImageDraw.Draw(planet)
    for i, yy in enumerate(range(pcy - pr + 90, pcy + 160, 64)):
        pd.line([pcx - pr, yy, pcx + pr, yy], fill=(10, 6, 34, 42), width=9)
    # 球面边缘压暗
    shade = Image.new("RGBA", (BG_W, BG_H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    sd.ellipse([pcx - pr, pcy - pr, pcx + pr, pcy + pr], outline=(6, 3, 20, 200), width=90)
    planet.alpha_composite(shade.filter(ImageFilter.GaussianBlur(38)))
    pd = ImageDraw.Draw(planet)
    pd.arc([pcx - pr, pcy - pr, pcx + pr, pcy + pr], start=180, end=360,
           fill=(190, 250, 255, 255), width=6)
    # 铬环：大半径扁椭圆，弧线横贯画面下部（先画整环，行星盖后半，前景补前弧）
    ring = Image.new("RGBA", (BG_W, BG_H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    for k, (col, wd) in enumerate([((255, 255, 255, 240), 9), ((0, 229, 255, 225), 15),
                                   ((255, 46, 166, 215), 21)]):
        rr = pr + 130 + k * 30
        rd.ellipse([pcx - rr, pcy - rr * 0.26, pcx + rr, pcy + rr * 0.26], outline=col, width=wd)
    ring = ring.rotate(11, resample=Image.BICUBIC, center=(pcx, pcy))
    out = bg.convert("RGBA")
    out.alpha_composite(ring)
    out.alpha_composite(planet)
    # 前弧：重绘椭圆下半弧并同角度旋转，盖在行星之前
    front = Image.new("RGBA", (BG_W, BG_H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(front)
    for k, (col, wd) in enumerate([((255, 255, 255, 240), 9), ((0, 229, 255, 225), 15),
                                   ((255, 46, 166, 215), 21)]):
        rr = pr + 130 + k * 30
        fd.arc([pcx - rr, pcy - rr * 0.26, pcx + rr, pcy + rr * 0.26],
               start=0, end=180, fill=col, width=wd)
    front = front.rotate(11, resample=Image.BICUBIC, center=(pcx, pcy))
    out.alpha_composite(front)
    return out.convert("RGB")


def bg_shot8():
    """铬海日出天空（海面在逐帧阶段绘制以便闪烁）"""
    sky = vgrad(BG_W, BG_H, [(0.0, (14, 6, 40)), (0.34, (52, 18, 96)),
                             (0.50, (150, 50, 160)), (0.575, (255, 120, 90)),
                             (0.62, (255, 190, 110)), (0.66, (30, 14, 60)), (1.0, (10, 6, 30))])
    neb = nebula_bg(BG_W, BG_H, [MAGENTA, VIOLET], seed_off=88, blobs=14)
    out = ImageChops.screen(sky, neb.point(lambda v: int(v * 0.45)))
    return out


SHOT_BG = [
    bg_shot1(),
    nebula_bg(BG_W, BG_H, [VIOLET, GOLD, MAGENTA], seed_off=22),
    nebula_bg(BG_W, BG_H, [CYAN, VIOLET], seed_off=33),
    nebula_bg(BG_W, BG_H, [MAGENTA, CYAN], seed_off=44),
    nebula_bg(BG_W, BG_H, [VIOLET, CYAN], seed_off=55),
    nebula_bg(BG_W, BG_H, [VIOLET, MAGENTA, CYAN], seed_off=66),
    nebula_bg(BG_W, BG_H, [MAGENTA, VIOLET], seed_off=77),
    bg_shot8(),
]
STARS_A = [star_layer(BG_W, BG_H, 260, i * 7 + 1, max_r=1.7, sparkle=6) for i in range(8)]
STARS_B = [star_layer(BG_W, BG_H, 130, i * 13 + 3, max_r=2.6, sparkle=12) for i in range(8)]


# ---------------- 各镜逐帧渲染 ----------------
def shot1(t):
    frame, zoom = base_frame(SHOT_BG[0], STARS_A[0], STARS_B[0], t)
    th = int(560 * zoom)
    spr = scaled(TRAVELER, th)
    cx, feet_y = W // 2, int(905 * (0.94 + 0.06 * zoom))
    paste_center(frame, GLOW_MAGENTA.resize((520, 520)), cx, feet_y - th * 0.55)
    frame.alpha_composite(spr, (cx - spr.width // 2, feet_y - th))
    staff_glow(frame, cx + int(148 * zoom), feet_y - th + int(150 * zoom), t, 170)
    text_fade(frame, "ASTRAL", W // 2, 205, 124, t, delay=0.35)
    text_fade(frame, "AGE", W // 2, 335, 150, t, delay=0.55)
    return frame


def shot2(t):
    frame, zoom = base_frame(SHOT_BG[1], STARS_A[1], STARS_B[1], t)
    th = 620
    spr = scaled(TRAVELER_ARM, th)
    cx, cy = W // 2, 705
    frame.alpha_composite(spr, (cx - spr.width // 2, cy - th // 2))
    hand_x, hand_y = cx - 123, cy - th // 2 + 115
    grow = ease_out(t / 1.15)
    radius = lerp(36, 205, grow) * (1 + 0.03 * math.sin(t * 4.0))
    paste_center(frame, GLOW_GOLD.resize((int(radius * 2.6), int(radius * 2.6))), hand_x, hand_y)
    draw_rune_ring(frame, hand_x, hand_y, radius, t * 38, color=GOLD, width=6, glyphs=16)
    draw_rune_ring(frame, cx, cy - 40, 300, -t * 14, color=(255, 190, 90), width=4,
                   glyphs=24, alpha=130)
    # 绕环金色粒子
    d = ImageDraw.Draw(frame)
    for i in range(14):
        a = math.radians(t * 55 + i * 360 / 14)
        px, py = hand_x + radius * 1.12 * math.cos(a), hand_y + radius * 1.12 * math.sin(a)
        d.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(255, 240, 190, 255))
    staff_glow(frame, cx + 148, cy - th // 2 + 150, t, 140)
    text_fade(frame, "AWAKEN", W // 2, 1135, 98, t)
    return frame


def shot3(t):
    frame, zoom = base_frame(SHOT_BG[2], STARS_A[2], STARS_B[2], t)
    d = ImageDraw.Draw(frame)
    # 铬金字塔
    apex = (W // 2, 430)
    bl, br = (W // 2 - 265, 905), (W // 2 + 265, 905)
    _shade_polygon(frame, [apex, br, (W // 2, 905)], (255, 240, 180), (190, 120, 40))
    _shade_polygon(frame, [apex, (W // 2, 905), bl], (220, 160, 60), (120, 70, 20))
    d = ImageDraw.Draw(frame)
    d.line([apex, bl], fill=(255, 250, 220, 255), width=4)
    d.line([apex, br], fill=(255, 250, 220, 255), width=4)
    d.line([apex, (W // 2, 905)], fill=(255, 255, 255, 200), width=3)
    # 光束（脉动）
    bw = 30 + 10 * math.sin(t * 5.2)
    beam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beam)
    bd.rectangle([W // 2 - bw, 40, W // 2 + bw, apex[1]], fill=(160, 245, 255, 120))
    bd.rectangle([W // 2 - bw * 0.45, 40, W // 2 + bw * 0.45, apex[1]], fill=(255, 255, 255, 200))
    frame.alpha_composite(beam.filter(ImageFilter.GaussianBlur(6)))
    paste_center(frame, GLOW_CYAN.resize((300, 300)), W // 2, apex[1])
    # 水晶方尖碑群（升起）
    rise = ease_out(t / 1.3)
    for (x, hh, hue, tilt) in [(86, 430, "cyan", -5), (168, 300, "violet", 4),
                                (552, 320, "magenta", -4), (636, 460, "cyan", 5),
                                (120, 210, "gold", 3), (604, 225, "violet", -3)]:
        draw_crystal(frame, x, 1010, hh * rise, 86, hue=hue, tilt=tilt)
    # 前景地面：暗色反射平面，旅者与碑群立于其上
    ground = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ggrad = vgrad(W, H, [(0.79, (44, 22, 92)), (0.88, (24, 12, 58)), (1.0, (10, 6, 30))])
    ggrad = ggrad.convert("RGBA")
    gmask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(gmask).rectangle([0, 1012, W, H], fill=255)
    ggrad.putalpha(gmask)
    ground.alpha_composite(ggrad)
    gd = ImageDraw.Draw(ground)
    gd.line([0, 1012, W, 1012], fill=(0, 229, 255, 190), width=4)
    # 金字塔在地面的 faint 倒影
    gd.polygon([(W // 2, 1012), (W // 2 - 150, 1130), (W // 2 + 150, 1130)],
               fill=(255, 200, 90, 36))
    frame.alpha_composite(ground)
    # 旅者前景
    spr = scaled(TRAVELER, 392)
    frame.alpha_composite(spr, (W // 2 - spr.width // 2, 1185 - 392))
    staff_glow(frame, W // 2 + 94, 1185 - 392 + 96, t, 120)
    text_fade(frame, "ASCEND", W // 2, 168, 98, t)
    return frame


def shot4(t):
    frame, zoom = base_frame(SHOT_BG[3], STARS_A[3], STARS_B[3], t)
    pcx, pcy, pr = W // 2, 595, 252
    # 门内星野：径向渐亮圆盘 + 星点（不用大辉光洗白）
    inner = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    idr = ImageDraw.Draw(inner)
    idr.ellipse([pcx - pr, pcy - pr, pcx + pr, pcy + pr], fill=(20, 11, 58, 255))
    frame.alpha_composite(inner)
    disc_glow = glow_dot(560, (58, 36, 158))
    disc = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    paste_center(disc, disc_glow, pcx, pcy)
    disc_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(disc_mask).ellipse([pcx - pr, pcy - pr, pcx + pr, pcy + pr], fill=255)
    disc.putalpha(ImageChops.multiply(disc.getchannel("A"), disc_mask))
    frame.alpha_composite(disc)
    inner_stars = crop_zoom(STARS_B[3], 1.25)
    frame.paste(inner_stars, (0, 0), disc_mask)
    # 漩涡星点（青白与品红交替，大点保证小图可读）
    d = ImageDraw.Draw(frame)
    for i in range(52):
        frac = i / 52
        a = math.radians(frac * 560 + t * 26)
        rr = 24 + frac * (pr - 38)
        px, py = pcx + rr * math.cos(a), pcy + rr * math.sin(a)
        s = 3.5 + 4.0 * frac
        col = (225, 252, 255, 255) if i % 3 else (255, 150, 225, 255)
        d.ellipse([px - s, py - s, px + s, py + s], fill=col)
    paste_center(frame, glow_sized(GLOW_CYAN, 150, 0.75), pcx, pcy)
    # 双环传送门
    draw_rune_ring(frame, pcx, pcy, pr, t * 22, color=CYAN, width=8, glyphs=20, inner=False)
    draw_rune_ring(frame, pcx, pcy, pr * 0.90, -t * 30, color=MAGENTA, width=5, glyphs=16,
                   inner=False)
    paste_center(frame, glow_sized(GLOW_CYAN, 560, 0.08), pcx, pcy)
    # 漂浮水晶
    for (x, y, hh, hue, ph) in [(96, 360, 130, "cyan", 0.0), (624, 330, 150, "violet", 1.7),
                                (84, 830, 110, "magenta", 3.1), (640, 860, 125, "cyan", 4.4),
                                (150, 180, 84, "gold", 2.2), (578, 168, 92, "magenta", 5.3)]:
        bob = math.sin(t * 1.8 + ph) * 13
        draw_crystal(frame, x, y + bob + hh, hh, 52, hue=hue, tilt=math.sin(t + ph) * 6)
    # 旅者踏门而过（横移 + 浮动）
    spr = scaled(TRAVELER, 520)
    mx = lerp(-34, 34, ease_inout(t / SHOT_DUR))
    bob = math.sin(t * 2.4) * 7
    frame.alpha_composite(spr, (pcx - spr.width // 2 + int(mx), pcy - 250 + int(bob)))
    staff_glow(frame, pcx + int(mx) + 124, pcy - 250 + int(bob) + 126, t, 140)
    text_fade(frame, "CROSS", W // 2, 1140, 104, t)
    return frame


def shot5(t):
    frame, zoom = base_frame(SHOT_BG[4], STARS_A[4], STARS_B[4], t)
    # 星图漩涡：螺旋星点 + 星座连线（缓慢旋转）
    cx, cy = W // 2, 560
    d = ImageDraw.Draw(frame)
    pts = []
    for i in range(9):
        a = math.radians(i * 40 + t * 7)
        rr = 300 + 26 * math.sin(t * 1.3 + i)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a) * 1.12))
    for i in range(len(pts)):
        d.line([pts[i], pts[(i + 1) % len(pts)]], fill=(0, 229, 255, 110), width=3)
    for i in range(60):
        frac = i / 60
        a = math.radians(frac * 720 + t * 10)
        rr = 40 + frac * 320
        px, py = cx + rr * math.cos(a), cy + rr * math.sin(a) * 1.12
        s = 2 + 2.5 * frac
        d.ellipse([px - s, py - s, px + s, py + s], fill=(190, 240, 255, 220))
    for (px, py) in pts:
        paste_center(frame, GLOW_CYAN.resize((56, 56)), px, py)
    # 近景旅者
    spr = scaled(TRAVELER_BUST, 770)
    frame.alpha_composite(spr, (cx - spr.width // 2, 660 - spr.height // 2))
    # 眼睛辉光脉动
    gs = int(96 * (1 + 0.16 * math.sin(t * 2.6)))
    for ex in (cx - 62, cx + 62):
        paste_center(frame, GLOW_CYAN.resize((gs, gs)), ex, 560)
    staff_glow(frame, cx + 332, 452, t, 170)
    text_fade(frame, "SEE", W // 2, 1046, 88, t)
    text_fade(frame, "BEYOND", W // 2, 1158, 88, t, delay=0.45)
    return frame


def shot6(t):
    frame, zoom = base_frame(SHOT_BG[5], STARS_A[5], STARS_B[5], t, drift=0.02)
    d = ImageDraw.Draw(frame)
    # 轨道环神殿（远景）：台阶基座 + 立柱 + 山墙 + 穹顶，轨道环高悬其上
    tx, ty = W // 2, 392
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([tx - 238, ty - 196, tx + 238, ty - 92], outline=(255, 215, 106, 235), width=9)
    rd.ellipse([tx - 268, ty - 206, tx + 268, ty - 82], outline=(0, 229, 255, 150), width=4)
    frame.alpha_composite(ring.rotate(-8, resample=Image.BICUBIC, center=(tx, ty - 144)))
    d = ImageDraw.Draw(frame)
    # 台阶基座（三层）
    for i, (hw, yy) in enumerate([(168, 34), (146, 20), (124, 6)]):
        d.rectangle([tx - hw, ty + yy, tx + hw, ty + yy + 13], fill=(70, 40, 130, 255))
        d.line([tx - hw, ty + yy, tx + hw, ty + yy], fill=(255, 215, 106, 255), width=3)
    # 立柱（5 根，高柱身）
    for k in range(-2, 3):
        x = tx + k * 46
        d.rectangle([x - 8, ty - 84, x + 8, ty + 6], fill=(205, 185, 255, 255))
        d.rectangle([x - 8, ty - 84, x - 2, ty + 6], fill=(255, 255, 255, 255))
    # 山墙（三角楣）+ 穹顶
    d.polygon([(tx - 128, ty - 84), (tx + 128, ty - 84), (tx, ty - 136)], fill=(90, 50, 160, 255))
    d.line([tx - 128, ty - 84, tx, ty - 136], fill=(255, 215, 106, 255), width=5)
    d.line([tx + 128, ty - 84, tx, ty - 136], fill=(255, 215, 106, 255), width=5)
    d.pieslice([tx - 46, ty - 168, tx + 46, ty - 104], start=180, end=360, fill=(110, 64, 190, 255))
    d.arc([tx - 46, ty - 168, tx + 46, ty - 104], start=180, end=360,
          fill=(255, 215, 106, 255), width=5)
    # 两侧水晶塔
    for sx_ in (tx - 196, tx + 196):
        d.rectangle([sx_ - 13, ty - 40, sx_ + 13, ty + 34], fill=(70, 40, 130, 255))
        d.line([sx_ - 13, ty - 40, sx_ + 13, ty - 40], fill=(255, 215, 106, 255), width=3)
    draw_crystal(frame, tx - 196, ty - 36, 74, 40, hue="cyan")
    draw_crystal(frame, tx + 196, ty - 36, 74, 40, hue="magenta")
    paste_center(frame, glow_sized(GLOW_GOLD, 230), tx, ty - 120)
    d = ImageDraw.Draw(frame)
    d.polygon([(tx, ty - 208), (tx + 17, ty - 166), (tx, ty - 132), (tx - 17, ty - 166)],
              fill=(90, 230, 255, 255))
    # 光之桥：透视光带 + 前进的光纹
    bridge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bridge)
    bd.polygon([(tx - 46, ty + 40), (tx + 46, ty + 40), (W - 70, H), (70, H)],
               fill=(60, 180, 255, 70))
    bd.line([tx - 46, ty + 40, 70, H], fill=(255, 215, 106, 235), width=6)
    bd.line([tx + 46, ty + 40, W - 70, H], fill=(255, 215, 106, 235), width=6)
    for i in range(7):
        f = ((i / 7) + t * 0.16) % 1.0
        y = lerp(ty + 60, H - 30, f ** 1.5)
        half = lerp(50, 290, f ** 1.5)
        bd.line([tx - half, y, tx + half, y], fill=(190, 245, 255, int(200 * (1 - f * 0.5))),
                width=int(3 + 6 * f))
    frame.alpha_composite(bridge)
    # 小小旅者走向神殿（远去：变小上移 + 步态浮动）
    p = ease_inout(t / SHOT_DUR)
    th = int(lerp(348, 264, p))
    spr = scaled(TRAVELER, th)
    bob = abs(math.sin(t * 5.2)) * -9
    feet = lerp(1085, 905, p) + bob
    frame.alpha_composite(spr, (W // 2 - spr.width // 2 + int(math.sin(t * 5.2) * 5),
                                int(feet - th)))
    text_fade(frame, "JOURNEY", W // 2, 148, 92, t)
    return frame


def shot7(t):
    frame, zoom = base_frame(SHOT_BG[6], STARS_A[6], STARS_B[6], t)
    bx, by = W // 2, 505
    # 星核辉光（先画，射线压在其上才看得见）
    paste_center(frame, glow_sized(GLOW_MAGENTA, 430, 0.8), bx, by)
    paste_center(frame, glow_sized(GLOW_WHITE, 260), bx, by)
    # 超新星射线（双层长射线穿出环外，旋转 + 脉动，白芯线）
    rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    for i in range(24):
        a = math.radians(i * 15 + t * 9)
        L = (585 + 120 * math.sin(t * 3.0 + i * 1.7)) * (1.0 if i % 2 == 0 else 0.70)
        wdt = 0.062
        p1 = (bx + 24 * math.cos(a - wdt), by + 24 * math.sin(a - wdt))
        p2 = (bx + L * math.cos(a), by + L * math.sin(a))
        p3 = (bx + 24 * math.cos(a + wdt), by + 24 * math.sin(a + wdt))
        col = (255, 210, 250, 248) if i % 2 == 0 else (170, 244, 255, 235)
        rd.polygon([p1, p2, p3], fill=col)
        rd.line([(bx + 40 * math.cos(a), by + 40 * math.sin(a)), p2],
                fill=(255, 255, 255, 250), width=4)
    for i in range(12):
        a = math.radians(i * 30 + 7.5 - t * 6)
        L = 400 + 70 * math.sin(t * 2.2 + i * 2.1)
        wdt = 0.045
        p1 = (bx + 24 * math.cos(a - wdt), by + 24 * math.sin(a - wdt))
        p2 = (bx + L * math.cos(a), by + L * math.sin(a))
        p3 = (bx + 24 * math.cos(a + wdt), by + 24 * math.sin(a + wdt))
        rd.polygon([p1, p2, p3], fill=(255, 235, 190, 200))
    frame.alpha_composite(rays.filter(ImageFilter.GaussianBlur(1)))
    # 星云环 + 冲击波
    d = ImageDraw.Draw(frame)
    d.ellipse([bx - 262, by - 262, bx + 262, by + 262], outline=(255, 46, 166, 175), width=9)
    d.ellipse([bx - 220, by - 220, bx + 220, by + 220], outline=(0, 229, 255, 140), width=5)
    sw = ((t * 0.45) % 1.0)
    r = 60 + sw * 430
    d.ellipse([bx - r, by - r, bx + r, by + r],
              outline=(255, 255, 255, int(120 * (1 - sw))), width=4)
    # 旅者 + 符文环
    spr = scaled(TRAVELER, 565)
    frame.alpha_composite(spr, (W // 2 - spr.width // 2, 800 - 565))
    draw_rune_ring(frame, W // 2, 585, 248, t * 26, color=GOLD, width=6, glyphs=20)
    staff_glow(frame, W // 2 + 135, 800 - 565 + 137, t, 165)
    text_fade(frame, "IGNITE", W // 2, 1145, 104, t)
    return frame


def shot8(t, frame_idx):
    frame, zoom = base_frame(SHOT_BG[7], STARS_A[7], STARS_B[7], t)
    sx, horizon, sr = W // 2, 780, 212
    # 铬海（先画）：海平线以下渐变 + 闪烁横纹 + 日光倒影柱
    sea = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sgrad = vgrad(W, H, [(0.61, (74, 32, 116)), (0.78, (32, 15, 72)), (1.0, (12, 6, 34))])
    sgrad = sgrad.convert("RGBA")
    smask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(smask).rectangle([0, horizon, W, H], fill=255)
    sgrad.putalpha(smask)
    sea.alpha_composite(sgrad)
    sd = ImageDraw.Draw(sea)
    r = np.random.RandomState(SEED + frame_idx // 3)
    for i in range(40):
        yy = horizon + 14 + i * 12 + r.uniform(-3, 3)
        if yy > H - 8:
            break
        ln = r.uniform(40, 240) * (0.5 + (yy - horizon) / (H - horizon))
        xx = r.uniform(0, W - ln)
        col = (255, 190, 140, 160) if i % 3 else (150, 230, 255, 140)
        sd.line([xx, yy, xx + ln, yy], fill=col, width=3)
    for i in range(26):
        yy = horizon + 16 + i * 18
        if yy > H - 10:
            break
        half = 26 + (yy - horizon) * 0.16
        xx = sx + r.uniform(-half, half)
        ln = r.uniform(18, 62)
        sd.line([xx - ln / 2, yy, xx + ln / 2, yy], fill=(255, 224, 175, 230), width=4)
    frame.alpha_composite(sea)
    # 铬日：圆心在海平线，渐变半圆 + 下部横向缝隙（80s 经典），画在海面之上
    sun = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grad = vgrad(W, H, [(0.36, (255, 242, 175)), (0.50, (255, 175, 92)),
                        (0.585, (255, 84, 162)), (0.64, (190, 70, 205))]).convert("RGBA")
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([sx - sr, horizon - sr, sx + sr, horizon + sr], fill=255)
    md.rectangle([0, horizon, W, H], fill=0)
    grad.putalpha(mask)
    sun.alpha_composite(grad)
    sd = ImageDraw.Draw(sun)
    for yy, gap in [(684, 6), (712, 9), (742, 13)]:
        sd.rectangle([sx - sr, yy, sx + sr, yy + gap], fill=(30, 14, 66, 255))
    # 缝隙只保留在日面内（重贴日面 alpha）
    sun.putalpha(ImageChops.multiply(sun.getchannel("A"), mask))
    frame.alpha_composite(sun)
    paste_center(frame, glow_sized(GLOW_GOLD, 520, 0.75), sx, horizon - 60)
    d = ImageDraw.Draw(frame)
    d.line([0, horizon, W, horizon], fill=(255, 214, 155, 255), width=4)
    # 旅者逆光走向日出（远去 + 步态浮动）+ 水中倒影
    p = ease_inout(t / SHOT_DUR)
    th = int(lerp(452, 402, p))
    spr = scaled(TRAVELER_DARK, th)
    bob = abs(math.sin(t * 4.6)) * -8
    feet = lerp(1045, 985, p) + bob
    x0 = W // 2 - spr.width // 2
    frame.alpha_composite(spr, (x0, int(feet - th)))
    refl = spr.transpose(Image.FLIP_TOP_BOTTOM)
    rarr = np.asarray(refl).astype(np.float32)
    rarr[..., 3] *= 0.30
    frame.alpha_composite(Image.fromarray(rarr.astype(np.uint8), "RGBA"), (x0, int(feet + 6)))
    staff_glow(frame, W // 2 + int(112 * th / 452), int(feet - th + 112 * th / 452), t, 130)
    text_fade(frame, "ASTRAL AGE", W // 2, 196, 74, t)
    text_fade(frame, "BEGINS", W // 2, 288, 58, t, delay=0.5)
    return frame


SHOT_FUNCS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, None]  # shot8 需 frame_idx


def render_frame(idx):
    shot = min(idx // int(FPS * SHOT_DUR), N_SHOTS - 1)
    t = (idx - shot * FPS * SHOT_DUR) / FPS
    if shot == 7:
        frame = shot8(t, idx)
    else:
        frame = SHOT_FUNCS[shot](t)
    # 镜间交叉淡化（最后 0.28 秒）
    fade_span = 0.28
    if t > SHOT_DUR - fade_span and shot < N_SHOTS - 1:
        nt = t - (SHOT_DUR - fade_span)
        nxt = SHOT_FUNCS[shot + 1](nt) if shot + 1 < 7 else shot8(nt, idx)
        a = clamp01(nt / fade_span)
        frame = Image.blend(frame.convert("RGB"), nxt.convert("RGB"), a).convert("RGBA")
    return finish_frame(frame, idx)


# ---------------- 音频合成（Am–F–C–G New Age pad + 轻琶音） ----------------
def synth_audio():
    sr = 44100
    n = int(sr * DUR)
    t = np.arange(n) / sr
    left = np.zeros(n)
    right = np.zeros(n)
    # 和弦进行：Am F C G 各 8 秒
    chords = [
        [110.00, 164.81, 220.00, 261.63, 329.63],   # Am
        [87.31, 130.81, 174.61, 220.00, 261.63],    # F
        [130.81, 196.00, 261.63, 329.63, 392.00],   # C
        [98.00, 146.83, 196.00, 246.94, 293.66],    # G
    ]
    seg = 8.0
    # Pad：每音双失谐正弦 + 弱谐波，段间 1.6 秒交叉淡化
    for ci, freqs in enumerate(chords):
        start = ci * seg
        end = start + seg + 1.6
        i0, i1 = int(start * sr), min(n, int(end * sr))
        tt = t[i0:i1] - start
        env = np.minimum(tt / 1.6, 1.0) * np.minimum(np.maximum((seg + 1.6 - tt) / 1.6, 0), 1.0)
        env = env ** 1.4
        seg_wave = np.zeros(i1 - i0)
        for fi, f in enumerate(freqs):
            amp = 0.16 / (1 + fi * 0.35)
            seg_wave += amp * np.sin(2 * np.pi * f * 0.9992 * tt)
            seg_wave += amp * np.sin(2 * np.pi * f * 1.0008 * tt + 0.7)
            seg_wave += amp * 0.28 * np.sin(2 * np.pi * f * 2 * tt)
            seg_wave += amp * 0.10 * np.sin(2 * np.pi * f * 3 * tt)
        # 缓慢滤波感：幅度呼吸 LFO
        seg_wave *= (0.82 + 0.18 * np.sin(2 * np.pi * 0.07 * tt + ci))
        seg_wave *= env
        left[i0:i1] += seg_wave * 0.96
        right[i0:i1] += seg_wave * 1.0
    # 琶音：和弦音上行轻拨弦，左右乒乓延迟
    arp_l = np.zeros(n)
    arp_r = np.zeros(n)
    step = 0.5
    pattern = [1, 2, 3, 4, 3, 2, 4, 3]
    note_t = 1.0
    k = 0
    while note_t < DUR - 1.2:
        ci = min(int(note_t // seg), 3)
        freqs = chords[ci]
        f = freqs[pattern[k % len(pattern)]] * 2
        i0 = int(note_t * sr)
        ln = int(1.4 * sr)
        i1 = min(n, i0 + ln)
        tt = np.arange(i1 - i0) / sr
        env = np.exp(-tt * 3.4) * np.minimum(tt / 0.012, 1.0)
        wave_n = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2 * tt)
                  + 0.12 * np.sin(2 * np.pi * f * 3 * tt)) * env * 0.16
        if k % 2 == 0:
            arp_l[i0:i1] += wave_n
        else:
            arp_r[i0:i1] += wave_n
        note_t += step
        k += 1
    # 乒乓回声
    delay = int(0.375 * sr)
    echo_l = np.zeros(n)
    echo_r = np.zeros(n)
    echo_l[delay:] += arp_r[:-delay] * 0.38
    echo_r[delay:] += arp_l[:-delay] * 0.38
    echo_l[2 * delay:] += arp_l[:-2 * delay] * 0.16
    echo_r[2 * delay:] += arp_r[:-2 * delay] * 0.16
    left += arp_l + echo_l
    right += arp_r + echo_r
    # 星光高音点缀（稀疏）
    r = np.random.RandomState(SEED + 42)
    for _ in range(16):
        st = r.uniform(2, DUR - 3)
        f = r.choice([1046.5, 1318.5, 1568.0, 1760.0, 2093.0])
        i0 = int(st * sr)
        ln = int(1.8 * sr)
        i1 = min(n, i0 + ln)
        tt = np.arange(i1 - i0) / sr
        env = np.exp(-tt * 2.2) * np.minimum(tt / 0.02, 1.0)
        wv = np.sin(2 * np.pi * f * tt) * env * 0.045
        if r.uniform() < 0.5:
            left[i0:i1] += wv
        else:
            right[i0:i1] += wv
    # 主输出：软削波 + 归一化 + 首尾淡入淡出
    stereo = np.stack([left, right], axis=1)
    stereo = np.tanh(stereo * 1.15)
    peak = np.max(np.abs(stereo)) or 1.0
    stereo *= 0.86 / peak
    fade = np.ones(n)
    fi = int(1.2 * sr)
    fo = int(2.0 * sr)
    fade[:fi] = np.linspace(0, 1, fi) ** 1.5
    fade[-fo:] = np.linspace(1, 0, fo) ** 1.5
    stereo *= fade[:, None]
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(TMP_WAV, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return TMP_WAV


# ---------------- 主流程 ----------------
def main():
    print(f"[astral] 合成音频 -> {TMP_WAV}", flush=True)
    synth_audio()
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", TMP_WAV,
        "-c:v", "libx264", "-preset", "medium", "-crf", "27",
        "-pix_fmt", "yuv420p", "-profile:v", "high",
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        "-shortest",
        OUT_MP4,
    ]
    print(f"[astral] 渲染 {N_FRAMES} 帧 -> {OUT_MP4}", flush=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for idx in range(N_FRAMES):
            frame = render_frame(idx)
            proc.stdin.write(frame.tobytes())
            if idx % 96 == 0:
                print(f"[astral] 帧 {idx}/{N_FRAMES}", flush=True)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "ignore")
    proc.wait()
    if proc.returncode != 0:
        print(err[-4000:], file=sys.stderr)
        raise SystemExit(f"ffmpeg 编码失败，退出码 {proc.returncode}")
    os.remove(TMP_WAV)
    size = os.path.getsize(OUT_MP4)
    print(f"[astral] 完成：{OUT_MP4}（{size / 1024 / 1024:.2f} MiB）", flush=True)


if __name__ == "__main__":
    main()
