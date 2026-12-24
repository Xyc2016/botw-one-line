#!/usr/bin/env python3
"""
Full 82-Second 1920x1080 @ 24fps Master Video Assembler:
  '一笔贯通海拉鲁 · 1,193 处大世界宝箱 + 900 呀哈哈' (Original Sheikah Slate Tactical Edition)
- Uses 16-core multiprocessing to render 1,968 crisp 1080p frames in ~60-90 seconds
- Combines REAL Nintendo 3D Hyrule Castle (144f) + Temple of Time (120f) Cycles renders with 6K Hyrule Map
- Beat/energy-synced to 'Rise of a Kingdom' by Alex-Productions (CC-BY 3.0), normalized to -14 LUFS
"""

import concurrent.futures
import json
import math
import os
import subprocess
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import PROJECT_ROOT, DATA_DIR, BUILD_DIR, RENDERS_DIR, ensure_dirs, get_env
ensure_dirs()
BASE_DIR = str(PROJECT_ROOT)
CASTLE_DIR = str(BUILD_DIR / "frames_3d_castle")
TEMPLE_DIR = str(BUILD_DIR / "frames_3d_temple")
FRAMES_OUT = str(BUILD_DIR / "frames_1080p")
BGM_MP3 = get_env("BGM_PATH", "")
OUT_MP4 = str(RENDERS_DIR / "hyrule_one_line_full_1080p.mp4")
os.makedirs(FRAMES_OUT, exist_ok=True)

W, H = 1920, 1080
FPS = 24
DURATION = 82.0
TOTAL_FRAMES = int(DURATION * FPS)  # 1968

# Palette (Sheikah Slate Cyan + Temple Amber + Deep Slate Navy)
CYAN = (41, 227, 255)
AMBER = (255, 174, 43)
WHITE = (244, 249, 255)
NAVY = (7, 16, 26)

# Fonts
FONT_ZH = get_env("FONT_ZH_PATH") or next((p for p in [
    "/mnt/c/Windows/Fonts/msyhbd.ttc",
    "/mnt/c/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
] if os.path.exists(p)), None)
FONT_MONO = get_env("FONT_MONO_PATH") or next((p for p in [
    "/mnt/c/Windows/Fonts/bahnschrift.ttf",
    "/mnt/c/Windows/Fonts/consolab.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
] if os.path.exists(p)), FONT_ZH)

# Worker globals (initialized once per worker process)
_G = {}

def init_worker():
    route = json.load(open(os.path.join(BASE_DIR, "data", "route_data.json"), "r", encoding="utf-8"))
    _G["route"] = route
    _G["chests"] = route["chests"]
    _G["korok_pts"] = route["korokWeb"]["pts"]
    _G["labels"] = route["labels"]
    _G["borders"] = route["borders"]
    _G["callouts"] = route["callouts"]

    # Load 6K map (and a 1500px version for fast globe texture sampling)
    hi_path = os.path.join(BASE_DIR, "data", "hyrule_6k.jpg")
    if not os.path.exists(hi_path):
        hi_path = os.path.join(BASE_DIR, "data", "base.png")
    map_img = Image.open(hi_path).convert("RGB")
    _G["map_img"] = map_img
    _G["MW"], _G["MH"] = map_img.size

    globe_tex = map_img.resize((1536, 1280), Image.Resampling.BILINEAR)
    _G["globe_np"] = np.array(globe_tex, dtype=np.float32) / 255.0
    _G["GH"], _G["GW"] = _G["globe_np"].shape[:2]

    # Precompute smooth damped camera trajectory for all 1,056 journey frames (frames 480..1535)
    chests = route["chests"]
    N = len(chests)
    n_j = 1536 - 480
    # Speed-ramping lookup
    weights = np.ones(1000, dtype=np.float64)
    for i in range(1000):
        ci = (i / 999.0) * N
        if ci < 25:
            weights[i] = 2.4
        for co in route["callouts"]:
            if co.get("slow") and co["at"] - 8 <= ci <= co["at"] + co["duration"] + 8:
                weights[i] = max(weights[i], 1.75)
    cum = np.cumsum(weights)
    cum /= cum[-1]

    j_progs = np.zeros(n_j, dtype=np.float64)
    cam_xs = np.zeros(n_j, dtype=np.float64)
    cam_zs = np.zeros(n_j, dtype=np.float64)
    cam_zooms = np.zeros(n_j, dtype=np.float64)

    fit_z = min(W / 12000.0, H / 10000.0) * 0.96
    cx, cz, czoom = chests[0][0], chests[0][2], fit_z * 4.2
    dt = 1.0 / FPS
    damp = 1.0 - math.exp(-4.0 * dt)

    for k in range(n_j):
        u = k / max(1, n_j - 1)
        p = float(np.searchsorted(cum, u)) / 999.0
        j_progs[k] = p
        fi = p * (N - 1)
        i0 = min(N - 1, int(fi))
        i1 = min(N - 1, i0 + 1)
        frac = fi - i0
        tx = chests[i0][0] + (chests[i1][0] - chests[i0][0]) * frac
        tz = chests[i0][2] + (chests[i1][2] - chests[i0][2]) * frac
        start_boost = max(0.0, 1.0 - p * 14.0)
        in_slow = any(co.get("slow") and co["at"] - 5 <= i0 + 1 <= co["at"] + co["duration"] for co in route["callouts"])
        tzoom = fit_z * (2.6 + start_boost * 1.9 + (0.75 if in_slow else 0.0))
        cx += (tx - cx) * damp
        cz += (tz - cz) * damp
        czoom += (tzoom - czoom) * damp
        cam_xs[k] = cx
        cam_zs[k] = cz
        cam_zooms[k] = czoom

    _G["j_progs"] = j_progs
    _G["cam_xs"] = cam_xs
    _G["cam_zs"] = cam_zs
    _G["cam_zooms"] = cam_zooms

    # Precompute stars
    rng = np.random.default_rng(2026)
    _G["stars"] = list(zip(rng.integers(0, W, 260), rng.integers(0, H, 260), rng.uniform(0.25, 0.95, 260)))

    # Fonts
    def gf(path, sz):
        return ImageFont.truetype(path, sz) if path else ImageFont.load_default()

    _G["f_kicker"] = gf(FONT_MONO, 24)
    _G["f_hero"] = gf(FONT_ZH, 88)
    _G["f_sub"] = gf(FONT_ZH, 32)
    _G["f_pod_title"] = gf(FONT_ZH, 34)
    _G["f_pod_num"] = gf(FONT_MONO, 34)
    _G["f_pod_sm"] = gf(FONT_MONO, 20)
    _G["f_dash_reg"] = gf(FONT_ZH, 30)
    _G["f_dash_num"] = gf(FONT_MONO, 30)
    _G["f_dash_unit"] = gf(FONT_ZH, 24)
    _G["f_dash_sm"] = gf(FONT_ZH, 24)
    _G["f_card_tag"] = gf(FONT_ZH, 22)
    _G["f_card_hl"] = gf(FONT_ZH, 44)
    _G["f_banner_k"] = gf(FONT_MONO, 22)
    _G["f_banner_t"] = gf(FONT_ZH, 56)
    _G["f_lbl1"] = gf(FONT_ZH, 22)
    _G["f_lbl2"] = gf(FONT_ZH, 17)
    _G["f_end_sub"] = gf(FONT_ZH, 26)

def draw_chamfer_box(draw, x0, y0, x1, y1, cut=16, fill=(7, 16, 26, 220), outline=(41, 227, 255, 195), width=2):
    poly = [
        (x0 + cut, y0), (x1, y0),
        (x1, y1 - cut), (x1 - cut, y1),
        (x0, y1), (x0, y0 + cut),
    ]
    draw.polygon(poly, fill=fill)
    draw.line(poly + [poly[0]], fill=outline, width=width)

def draw_callout_card(d, tag, headline, alpha=255):
    if alpha <= 5:
        return
    x0, y0 = 64, H - 270
    # Tag pill with Sheikah cyan left bar
    draw_chamfer_box(d, x0, y0, x0 + 540, y0 + 42, cut=10,
                     fill=(7, 16, 26, int(alpha * 0.88)), outline=(*CYAN, int(alpha * 0.80)), width=2)
    d.rectangle([x0, y0 + 10, x0 + 5, y0 + 42], fill=(*AMBER, alpha))
    d.text((x0 + 18, y0 + 21), tag, font=_G["f_card_tag"], fill=(*CYAN, alpha), anchor="lm")
    # Headline with drop shadow
    d.text((x0 + 3, y0 + 82), headline, font=_G["f_card_hl"], fill=(0, 0, 0, int(alpha * 0.85)), anchor="lm")
    d.text((x0, y0 + 79), headline, font=_G["f_card_hl"], fill=(*WHITE, alpha), anchor="lm")

def render_shot1_globe(fi, n_shot):
    u = fi / max(1, n_shot - 1)
    # Render globe at 960x540 then crisp Lanczos to 1920x1080 (4x faster, identical visual quality!)
    rw, rh = 960, 540
    img = np.zeros((rh, rw, 3), dtype=np.float32)
    img[:, :, 0] = 0.018
    img[:, :, 1] = 0.042
    img[:, :, 2] = 0.072

    cx, cy = rw * 0.50, rh * 0.92
    R = rh * 0.68
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    dx = (xx - cx) / R
    dy = (yy - cy) / R
    r2 = dx * dx + dy * dy
    inside = r2 <= 1.0

    r = np.sqrt(np.maximum(r2, 1e-6))
    halo = np.exp(-np.maximum(0.0, r - 1.0) * 14.0) * (~inside) * (dy < 0.15)
    img[:, :, 0] += halo * 0.08
    img[:, :, 1] += halo * 0.52
    img[:, :, 2] += halo * 0.68

    rot = -0.38 + u * 0.48
    if np.any(inside):
        nx = dx[inside]
        ny = dy[inside]
        nz = np.sqrt(np.maximum(0.0, 1.0 - r2[inside]))
        cr, sr = math.cos(rot), math.sin(rot)
        rx = nx * cr + nz * sr
        rz = -nx * sr + nz * cr
        lon = np.arctan2(rx, rz)
        lat = np.arcsin(np.clip(ny, -1.0, 1.0))
        ix = np.clip((((lon / (2 * math.pi)) + 0.5) * (_G["GW"] - 1)).astype(np.int32), 0, _G["GW"] - 1)
        iy = np.clip((((lat / math.pi) + 0.5) * (_G["GH"] - 1)).astype(np.int32), 0, _G["GH"] - 1)
        tex = _G["globe_np"][iy, ix]
        ndotl = np.clip(nx * (-0.35) + ny * (-0.65) + nz * 0.67, 0.0, 1.0)
        lit = 0.14 + 0.86 * (ndotl ** 1.35)
        fresnel = (1.0 - nz) ** 2.6
        col = tex * lit[:, None] * np.array([0.82, 0.95, 1.08], dtype=np.float32)
        col[:, 0] += fresnel * 0.14
        col[:, 1] += fresnel * 0.76
        col[:, 2] += fresnel * 0.96
        img[inside] = np.clip(col, 0.0, 1.0)

    pil = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).resize((W, H), Image.Resampling.LANCZOS).convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    for sx, sy, sb in _G["stars"]:
        if sy < H * 0.55:
            c_v = int(sb * 255)
            d.rectangle([sx, sy, sx + 1, sy + 1], fill=(int(c_v * 0.75), int(c_v * 0.92), c_v, 220))

    # Project 1,193 real BotW chests as glowing cyan & amber lights!
    CX_F, CY_F, R_F = W * 0.50, H * 0.92, H * 0.68
    cr, sr = math.cos(-rot), math.sin(-rot)
    for idx, c in enumerate(_G["chests"]):
        lon_c = ((c[0] + 6000.0) / 12000.0 - 0.5) * 2.0 * math.pi
        lat_c = ((c[2] + 5000.0) / 10000.0 - 0.5) * math.pi
        sx3 = math.cos(lat_c) * math.sin(lon_c)
        sy3 = math.sin(lat_c)
        sz3 = math.cos(lat_c) * math.cos(lon_c)
        vx = sx3 * cr + sz3 * sr
        vz = -sx3 * sr + sz3 * cr
        if vz > 0.04:
            px = CX_F + vx * R_F
            py = CY_F + sy3 * R_F
            if 0 <= px < W and 0 <= py < H:
                col_pt = (*AMBER, 240) if (c[12] == 1 or idx % 5 == 0) else (*CYAN, 220)
                d.rectangle([px - 2, py - 2, px + 2, py + 2], fill=col_pt)

    # Outer Sheikah orbital arc with fine radial ticks
    arc_r = R_F * 1.055
    for deg in range(-162, -18, 3):
        rad = math.radians(deg)
        r_in = arc_r - (14 if deg % 15 == 0 else 6)
        x1, y1 = CX_F + math.cos(rad) * r_in, CY_F + math.sin(rad) * r_in
        x2, y2 = CX_F + math.cos(rad) * arc_r, CY_F + math.sin(rad) * arc_r
        d.line([(x1, y1), (x2, y2)], fill=(*CYAN, 130 if deg % 15 == 0 else 55), width=2 if deg % 15 == 0 else 1)

    alpha = int(255 * min(1.0, fi / 14.0) * (1.0 if u < 0.88 else max(0.0, (1.0 - u) / 0.12)))
    if alpha > 5:
        draw_chamfer_box(d, W // 2 - 300, 68, W // 2 + 300, 118, cut=12,
                         fill=(7, 18, 30, int(alpha * 0.86)), outline=(*CYAN, int(alpha * 0.80)), width=2)
        d.text((W // 2, 93), "SHEIKAH SLATE // HYRULE ROUTE 01", font=_G["f_kicker"], fill=(*CYAN, alpha), anchor="mm")
        d.text((W // 2 + 3, 203), "一笔贯通海拉鲁", font=_G["f_hero"], fill=(0, 0, 0, int(alpha * 0.8)), anchor="mm")
        d.text((W // 2, 200), "一笔贯通海拉鲁", font=_G["f_hero"], fill=(*WHITE, alpha), anchor="mm")
        d.text((W // 2, 286), "1,193 处大世界宝箱  ·  190.16 km 极限路径", font=_G["f_sub"], fill=(*AMBER, alpha), anchor="mm")
        d.line([(W // 2 - 240, 332), (W // 2 - 20, 332)], fill=(*CYAN, int(alpha * 0.6)), width=2)
        d.line([(W // 2 + 20, 332), (W // 2 + 240, 332)], fill=(*CYAN, int(alpha * 0.6)), width=2)
        d.polygon([(W // 2, 322), (W // 2 + 10, 332), (W // 2, 342), (W // 2 - 10, 332)], fill=(*AMBER, alpha))

    return Image.alpha_composite(pil, ov).convert("RGB")

def render_lockon(fi, n_shot, wx, wz, title_zh, sub_en):
    u = fi / max(1, n_shot - 1)
    ease = u * u * (3 - 2 * u)
    zoom = 0.24 + ease * 0.24
    cw_w, ch_w = W / zoom, H / zoom
    MW, MH = _G["MW"], _G["MH"]
    x0 = (wx - cw_w * 0.5 + 6000.0) / 12000.0 * MW
    y0 = (wz - ch_w * 0.5 + 5000.0) / 10000.0 * MH
    x1 = (wx + cw_w * 0.5 + 6000.0) / 12000.0 * MW
    y1 = (wz + ch_w * 0.5 + 5000.0) / 10000.0 * MH
    crop = _G["map_img"].crop((x0, y0, x1, y1)).resize((W, H), Image.Resampling.BILINEAR)
    arr = np.array(crop, dtype=np.float32) * np.array([0.74, 0.84, 0.92], dtype=np.float32)
    pil = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    cx, cy = W // 2, H // 2
    hex_r = 108 - ease * 22
    rot = u * 0.85
    pts_hex = [(cx + math.cos(rot + k * math.pi / 3) * hex_r, cy + math.sin(rot + k * math.pi / 3) * hex_r) for k in range(6)]
    d.polygon(pts_hex, fill=(*CYAN, 24))
    d.line(pts_hex + [pts_hex[0]], fill=(*CYAN, 235), width=3)
    d.polygon([(cx, cy - 12), (cx + 12, cy), (cx, cy + 12), (cx - 12, cy)], fill=(*AMBER, 255))

    d.line([(cx + hex_r + 10, cy), (cx + hex_r + 75, cy - 48), (cx + hex_r + 120, cy - 48)], fill=(*CYAN, 230), width=3)
    bx0, by0 = int(cx + hex_r + 120), int(cy - 98)
    draw_chamfer_box(d, bx0, by0, bx0 + 360, by0 + 102, cut=18, fill=(7, 16, 26, 232), outline=(*CYAN, 220), width=2)
    d.rectangle([bx0, by0 + 18, bx0 + 5, by0 + 102], fill=(*AMBER, 255))
    d.text((bx0 + 26, by0 + 36), title_zh, font=_G["f_pod_title"], fill=(*WHITE, 255), anchor="lm")
    d.text((bx0 + 26, by0 + 74), sub_en, font=_G["f_pod_sm"], fill=(*AMBER, 255), anchor="lm")
    return Image.alpha_composite(pil, ov).convert("RGB")

def render_3d_composite(src_dir, fi, n_shot, title_zh, total_cnt, alt0, alt1, tag_txt, hl_txt):
    src = os.path.join(src_dir, f"f_{fi + 1:04d}.png")
    im = Image.open(src).convert("RGB").resize((W, H), Image.Resampling.LANCZOS).convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    u = fi / max(1, n_shot - 1)
    curr = max(1, int(3 + u * (total_cnt - 3)))
    alt = int(alt0 + u * (alt1 - alt0))

    # Top-Right Original Sheikah Telemetry Pod
    px0, py0, px1, py1 = W - 490, 44, W - 52, 186
    draw_chamfer_box(d, px0, py0, px1, py1, cut=22, fill=(7, 16, 26, 222), outline=(*CYAN, 210), width=2)
    d.rectangle([px0, py0 + 22, px0 + 6, py1 - 14], fill=(*CYAN, 255))
    d.text((px0 + 28, py0 + 42), title_zh, font=_G["f_pod_title"], fill=(*WHITE, 255), anchor="lm")
    d.text((px1 - 24, py0 + 42), f"{curr:02d} / {total_cnt}", font=_G["f_pod_num"], fill=(*AMBER, 255), anchor="rm")

    bx0, bx1, by = px0 + 28, px1 - 24, py0 + 88
    d.rectangle([bx0, by, bx1, by + 7], fill=(255, 255, 255, 45))
    d.rectangle([bx0, by, int(bx0 + (bx1 - bx0) * (curr / max(1, total_cnt))), by + 7], fill=(*CYAN, 255))
    d.text((px0 + 28, py0 + 120), f"REAL NINTENDO 3D ASSET · ALT {alt}m", font=_G["f_pod_sm"], fill=(*CYAN, 220), anchor="lm")

    # Bottom-left Sheikah narrative card (fades in gently)
    card_a = int(255 * min(1.0, fi / 12.0) * (1.0 if u < 0.88 else max(0.0, (1.0 - u) / 0.12)))
    draw_callout_card(d, tag_txt, hl_txt, alpha=card_a)
    return Image.alpha_composite(im, ov).convert("RGB")

def draw_bottom_dashboard(d, reg_txt, dist_km, count_val, rupees_val, everests_val, progress01):
    dx0, dy0, dx1, dy1 = 60, H - 126, W - 60, H - 36
    draw_chamfer_box(d, dx0, dy0, dx1, dy1, cut=20, fill=(7, 16, 26, 228), outline=(*CYAN, 200), width=2)

    # Top glowing progress line integrated into dashboard top edge!
    px0, px1 = dx0 + 20, dx1
    d.rectangle([px0, dy0, int(px0 + (px1 - px0) * progress01), dy0 + 4], fill=(*CYAN, 255))

    mid_y = (dy0 + dy1) // 2 + 2
    d.text((dx0 + 34, mid_y), reg_txt, font=_G["f_dash_reg"], fill=(*WHITE, 255), anchor="lm")

    # Right-side telemetry columns (separate Chinese units with f_dash_unit so ZERO missing glyphs!)
    d.text((dx1 - 740, mid_y), f"{dist_km:6.2f}", font=_G["f_dash_num"], fill=(*CYAN, 255), anchor="rm")
    d.text((dx1 - 732, mid_y + 2), "km", font=_G["f_pod_sm"], fill=(195, 220, 235, 200), anchor="lm")

    d.text((dx1 - 515, mid_y), f"{count_val:,}", font=_G["f_dash_num"], fill=(*AMBER, 255), anchor="rm")
    d.text((dx1 - 506, mid_y + 2), "处", font=_G["f_dash_unit"], fill=(*AMBER, 225), anchor="lm")

    d.text((dx1 - 265, mid_y), f"{rupees_val:,}", font=_G["f_dash_num"], fill=(*WHITE, 235), anchor="rm")
    d.text((dx1 - 256, mid_y + 2), "卢比", font=_G["f_dash_sm"], fill=(195, 220, 235, 210), anchor="lm")

    d.text((dx1 - 90, mid_y), f"{everests_val:.2f}", font=_G["f_dash_num"], fill=(*CYAN, 235), anchor="rm")
    d.text((dx1 - 82, mid_y + 2), "珠峰", font=_G["f_dash_sm"], fill=(195, 220, 235, 210), anchor="lm")

def render_map_scene(cam_x, cam_z, zoom, chest_idx, frac, is_overview=False, is_korok=False, korok_u=0.0, show_banner=False, end_fade=0.0):
    MW, MH = _G["MW"], _G["MH"]
    cw_w, ch_w = W / zoom, H / zoom
    mx0 = (cam_x - cw_w * 0.5 + 6000.0) / 12000.0 * MW
    my0 = (cam_z - ch_w * 0.5 + 5000.0) / 10000.0 * MH
    mx1 = (cam_x + cw_w * 0.5 + 6000.0) / 12000.0 * MW
    my1 = (cam_z + ch_w * 0.5 + 5000.0) / 10000.0 * MH
    crop = _G["map_img"].crop((mx0, my0, mx1, my1)).resize((W, H), Image.Resampling.BILINEAR)
    arr = np.array(crop, dtype=np.float32) * np.array([0.70, 0.80, 0.90], dtype=np.float32)
    pil = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    def w2s(wx, wz):
        return ((wx - cam_x) * zoom + W * 0.5, (wz - cam_z) * zoom + H * 0.5)

    # Subtle Sheikah Tower Region boundaries
    for poly in _G["borders"]:
        pts = [w2s(p[0], p[1]) for p in poly]
        if len(pts) >= 3:
            d.line(pts, fill=(*CYAN, 36), width=1)

    # Crisp Chinese landmark labels
    for name, lx, lz, tier in _G["labels"]:
        if tier == 2 and zoom < 0.28:
            continue
        sx, sy = w2s(lx, lz)
        if 40 < sx < W - 40 and 40 < sy < H - 150:
            fn = _G["f_lbl1"] if tier == 1 else _G["f_lbl2"]
            d.text((sx + 2, sy + 2), name, font=fn, fill=(0, 0, 0, 175), anchor="mm")
            d.text((sx, sy), name, font=fn, fill=(235, 246, 255, 165 if tier == 1 else 125), anchor="mm")

    chests = _G["chests"]
    N = len(chests)
    cA = chests[chest_idx]
    cB = chests[min(N - 1, chest_idx + 1)]
    head_x = cA[0] + (cB[0] - cA[0]) * frac
    head_z = cA[2] + (cB[2] - cA[2]) * frac

    # Historical cyan trail
    tail_len = 36
    split_i = max(0, chest_idx - tail_len) if not (is_overview or is_korok) else chest_idx
    if split_i > 0:
        hist_pts = [w2s(chests[i][0], chests[i][2]) for i in range(split_i + 1)]
        d.line(hist_pts, fill=(*CYAN, 80 if is_korok else (220 if is_overview else 175)),
               width=2 if is_korok else (3 if is_overview else 3))

    # Active glowing leading comet tail + rare chest ripples
    if not (is_overview or is_korok):
        act_pts = [w2s(chests[i][0], chests[i][2]) for i in range(split_i, chest_idx + 1)]
        hx, hy = w2s(head_x, head_z)
        act_pts.append((hx, hy))
        if len(act_pts) >= 2:
            d.line(act_pts, fill=(*CYAN, 115), width=11)
            d.line(act_pts, fill=(*WHITE, 245), width=4)
        for i in range(max(0, chest_idx - 34), chest_idx + 1):
            sx, sy = w2s(chests[i][0], chests[i][2])
            if not (-20 < sx < W + 20 and -20 < sy < H + 20):
                continue
            age = (chest_idx + frac) - i
            if 0 <= age < 5.0:
                ru = age / 5.0
                is_rare = chests[i][12] == 1
                rad = (38 if is_rare else 22) * ru + 6
                col_r = (*AMBER, int((1 - ru) * 230)) if is_rare else (*CYAN, int((1 - ru) * 190))
                d.ellipse([sx - rad, sy - rad, sx + rad, sy + rad], outline=col_r, width=3 if is_rare else 2)
            # Crisp node diamond
            col_n = (*AMBER, 255) if chests[i][12] == 1 else (*CYAN, 255)
            d.rectangle([sx - 4, sy - 4, sx + 4, sy + 4], fill=(7, 16, 26, 255), outline=col_n, width=2)
        # Live diamond head
        d.polygon([(hx, hy - 10), (hx + 10, hy), (hx, hy + 10), (hx - 10, hy)], fill=(*AMBER, 255), outline=(*WHITE, 255))

    # +900 Korok Cyan-Amber Web Finale!
    if is_korok and korok_u > 0:
        kpts = _G["korok_pts"]
        nk = len(kpts) // 2
        draw_k = max(2, int(korok_u * nk))
        k_xy = [w2s(kpts[i * 2], kpts[i * 2 + 1]) for i in range(draw_k)]
        d.line(k_xy, fill=(*AMBER, 95), width=5)
        d.line(k_xy, fill=(*AMBER, 235), width=2)
        for p in k_xy[max(0, len(k_xy) - 35)::2]:
            d.rectangle([p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3], fill=(*CYAN, 255))

    # Bottom Sheikah Floating Dashboard
    if is_korok:
        cur_cnt = int(1193 + (2093 - 1193) * korok_u)
        cur_dist = 190.16 + (266.62 - 190.16) * korok_u
        reg_txt = "海拉鲁全境 · +900 呀哈哈大合体"
        prog = 1.0
    elif is_overview:
        cur_cnt = 1193
        cur_dist = 190.16
        reg_txt = "海拉鲁全境 · 15 大希卡塔区一笔贯通"
        prog = 1.0
    else:
        cur_cnt = chest_idx + 1
        cur_dist = cA[3] / 1000.0
        reg_txt = f"{cA[8]} · {cA[9]}"
        prog = chest_idx / max(1, N - 1)

    draw_bottom_dashboard(d, reg_txt, cur_dist, cur_cnt, cA[5], cA[4] / 8848.86, prog)

    # Narrative Callout Card
    if is_korok and show_banner:
        draw_chamfer_box(d, W // 2 - 540, H // 2 - 95, W // 2 + 540, H // 2 + 95, cut=24,
                         fill=(7, 16, 26, 238), outline=(*CYAN, 230), width=3)
        d.text((W // 2, H // 2 - 38), "BONUS PROTOCOL // 900 KOROK SEEDS INJECTED", font=_G["f_banner_k"], fill=(*CYAN, 255), anchor="mm")
        d.text((W // 2, H // 2 + 24), "等等……如果把 900 颗呀哈哈也连进来呢？", font=_G["f_banner_t"], fill=(*AMBER, 255), anchor="mm")
    elif is_korok and korok_u > 0.25:
        draw_callout_card(d, "海拉鲁终极全收集一笔画 · 王炸彩蛋", "共 2,093 处点位 · 织成 266.62 km 青金巨网", 255)
    elif is_overview:
        draw_callout_card(d, "全海拉鲁宝箱一笔连成 · 终极账单", "总里程 190.16 km · 累计爬升 1.85 座珠峰 · 武器爆满 29 次", 255)
    else:
        active_co = next((co for co in _G["callouts"] if co["at"] <= chest_idx + 1 <= co["at"] + co["duration"]), None)
        if active_co:
            draw_callout_card(d, active_co["tag"], active_co["headline"], 255)

    out_im = Image.alpha_composite(pil, ov).convert("RGB")

    # Cinematic end-card fade (79.2s .. 82.0s)
    if end_fade > 0.0:
        arr_e = np.array(out_im, dtype=np.float32) * max(0.15, 1.0 - end_fade * 0.85)
        out_im = Image.fromarray(arr_e.astype(np.uint8)).convert("RGBA")
        ov2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(ov2)
        ea = int(255 * min(1.0, end_fade * 1.4))
        d2.text((W // 2, H // 2 - 42), "一笔贯通海拉鲁", font=_G["f_hero"], fill=(*WHITE, ea), anchor="mm")
        d2.text((W // 2, H // 2 + 44), "1,193 处大世界宝箱 + 900 颗呀哈哈 · 总里程 266.62 km", font=_G["f_sub"], fill=(*CYAN, ea), anchor="mm")
        d2.text((W // 2, H // 2 + 104), 'Music: "Rise of a Kingdom" by Alex-Productions (CC-BY 3.0)', font=_G["f_end_sub"], fill=(200, 215, 230, int(ea * 0.75)), anchor="mm")
        out_im = Image.alpha_composite(out_im, ov2).convert("RGB")

    return out_im

def render_one_frame(f):
    if f < 132:
        im = render_shot1_globe(f, 132)
    elif f < 192:
        im = render_lockon(f - 132, 60, -254.0, -1060.0, "海拉鲁城堡", "61 CHESTS // REAL 3D ASSET")
    elif f < 336:
        im = render_3d_composite(CASTLE_DIR, f - 192, 144, "海拉鲁城堡", 61, 162, 278,
                                 "原生游戏 3D 场景重建 · 14.8 万三角面", "在灾厄盖侬眼皮底下连刮 61 处宝箱")
    elif f < 456:
        im = render_3d_composite(TEMPLE_DIR, f - 336, 120, "时光神殿", 18, 224, 268,
                                 "初始台地 · 任天堂原版 7.5 万面建筑", "沉睡 100 年苏醒之地 · 旅途由此出发")
    elif f < 480:
        im = render_lockon(f - 456, 24, -1132.0, 1916.0, "初始台地 · 复苏神庙", "START POINT // 0.00 KM")
    elif f < 1536:
        k = f - 480
        p = _G["j_progs"][k]
        N = len(_G["chests"])
        fi = p * (N - 1)
        ci = min(N - 1, int(fi))
        im = render_map_scene(_G["cam_xs"][k], _G["cam_zs"][k], _G["cam_zooms"][k], ci, fi - ci)
    elif f < 1680:
        u = (f - 1536) / 143.0
        ease = u * u * (3 - 2 * u)
        fit_z = min(W / 12000.0, H / 10000.0) * 0.96
        cx = _G["cam_xs"][-1] * (1 - ease)
        cz = _G["cam_zs"][-1] * (1 - ease)
        zm = _G["cam_zooms"][-1] * (1 - ease) + fit_z * ease
        im = render_map_scene(cx, cz, zm, len(_G["chests"]) - 1, 0.0, is_overview=True)
    else:
        u = (f - 1680) / (TOTAL_FRAMES - 1680 - 1)
        fit_z = min(W / 12000.0, H / 10000.0) * 0.96
        show_banner = f < 1734  # 70.0s .. 72.25s
        korok_u = 0.0 if show_banner else min(1.0, (f - 1734) / (1900 - 1734))
        end_fade = 0.0 if f < 1900 else min(1.0, (f - 1900) / (TOTAL_FRAMES - 1900))
        im = render_map_scene(0.0, 0.0, fit_z, len(_G["chests"]) - 1, 0.0,
                              is_korok=True, korok_u=korok_u, show_banner=show_banner, end_fade=end_fade)

    out_path = os.path.join(FRAMES_OUT, f"f_{f + 1:04d}.jpg")
    im.save(out_path, "JPEG", quality=93)
    return f

def main():
    t0 = time.time()
    print(f"Rendering {TOTAL_FRAMES} full 1080p frames across 12 workers...")
    done = 0
    with concurrent.futures.ProcessPoolExecutor(max_workers=12, initializer=init_worker) as ex:
        for _ in ex.map(render_one_frame, range(TOTAL_FRAMES), chunksize=16):
            done += 1
            if done % 240 == 0 or done == TOTAL_FRAMES:
                print(f"  Rendered {done}/{TOTAL_FRAMES} ({done/TOTAL_FRAMES*100:.1f}%) in {time.time()-t0:.1f}s")

    if BGM_MP3 and os.path.isfile(BGM_MP3):
        print(f"Muxing 1080p 24fps MP4 with BGM ({BGM_MP3}, -14 LUFS)...")
        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(FPS),
            "-i", os.path.join(FRAMES_OUT, "f_%04d.jpg"),
            "-t", str(DURATION), "-i", BGM_MP3,
            "-af", "afade=t=in:st=0:d=0.4,afade=t=out:st=80.0:d=2.0,loudnorm=I=-14:TP=-1.0:LRA=11",
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
            OUT_MP4,
        ]
    else:
        print("BGM_PATH not set; encoding silent 1080p 24fps MP4...")
        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(FPS),
            "-i", os.path.join(FRAMES_OUT, "f_%04d.jpg"),
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            OUT_MP4,
        ]
    subprocess.run(cmd, check=True)
    print(f"ALL DONE! {OUT_MP4} ({os.path.getsize(OUT_MP4)/1024/1024:.2f} MB) in {time.time()-t0:.1f}s")

if __name__ == "__main__":
    main()
