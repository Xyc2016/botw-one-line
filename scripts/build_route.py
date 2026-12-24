#!/usr/bin/env python3
"""
v2 Cinema Data Pipeline for '如何一条线开完海拉鲁全部宝箱？'
- Uses 1,193 normal-mode overworld chests + 900 Korok seeds from zeldamods/objmap
- Computes real Link Wealth & Suffering stats (Rupees, Gems, Weapons, Vertical Climb in Everests)
- Solves 3D-aware TSP for 1,193 chests AND bonus 2,093-node (Chests + 900 Koroks) Golden Web Finale
- Crops real 220x220 topography directly from MrCheeze's game-extracted BotW heightmap.png
- Exports simplified Tower borders & iconic Chinese map labels
"""

import json
import math
import os
import time
import numpy as np
from PIL import Image

from config import DATA_DIR, ensure_dirs
ensure_dirs()

TOWER_NAMES = {
    "Tower01": "海布拉",
    "Tower02": "塔邦挞",
    "Tower03": "格鲁德高地",
    "Tower04": "格鲁德沙漠",
    "Tower05": "克洛格森林",
    "Tower06": "中央海拉鲁",
    "Tower07": "初始台地",
    "Tower08": "双子山",
    "Tower09": "费罗尼湖畔",
    "Tower10": "奥尔汀",
    "Tower11": "阿卡莱",
    "Tower12": "拉聂尔",
    "Tower13": "哈特尔",
    "Tower14": "费罗尼",
    "Tower15": "海拉鲁丘陵",
}

LANDMARKS = [
    ("复苏神庙", -1132, 1916, 1),
    ("时光神殿", -812, 1966, 2),
    ("海利亚山", -1380, 2240, 2),
    ("初始台地", -850, 1850, 1),
    ("海拉鲁城堡", -254, -1060, 1),
    ("城堡城镇遗迹", -254, -440, 2),
    ("海拉鲁平原", -400, 450, 1),
    ("竞技场遗迹", -1150, 1270, 2),
    ("双子山", 1200, 1850, 1),
    ("双子驿站", 1770, 1930, 2),
    ("卡卡利科村", 1830, 1000, 1),
    ("哈特诺村", 3360, 2130, 1),
    ("哈特诺研究所", 3778, 2125, 2),
    ("哈特诺海湾", 3900, 2600, 2),
    ("拉聂尔山", 3860, 1320, 1),
    ("塞哈特诺岛", 4620, 3530, 1),
    ("沃托里村", 2900, 3450, 1),
    ("费罗尼雨林", 1500, 3050, 1),
    ("海利亚湖", -30, 2650, 1),
    ("海利亚大桥", -40, 2320, 2),
    ("格鲁德小镇", -3830, 2890, 1),
    ("格鲁德沙漠", -3200, 3100, 1),
    ("卡拉卡拉集市", -3260, 2550, 2),
    ("依盖队基地", -3550, 1400, 2),
    ("格鲁德高地", -4150, 1320, 1),
    ("格鲁德峡谷", -2400, 2250, 2),
    ("八英雄像", -4360, 490, 2),
    ("利特村", -3618, -1808, 1),
    ("塔邦挞大桥", -2940, -560, 2),
    ("塔邦挞雪原", -1650, -2500, 2),
    ("海布拉山顶", -2950, -3130, 1),
    ("海布拉雪山", -3300, -2600, 2),
    ("北洛美城堡", -820, -3540, 2),
    ("忘却神殿", -1070, -2650, 2),
    ("雷之台地", -2320, -490, 2),
    ("萨托利山", -2270, 620, 2),
    ("克洛格森林", 420, -2140, 1),
    ("奥尔汀大化石", 1420, -3720, 2),
    ("死亡之山", 2530, -2620, 1),
    ("鼓隆城", 1680, -2450, 1),
    ("奥尔汀峡谷", 2150, -1700, 2),
    ("阿卡莱堡垒", 3308, -1500, 2),
    ("一始村", 3970, -1610, 1),
    ("阿卡莱研究所", 4520, -3150, 2),
    ("洛美岛迷宫", 4650, -3720, 1),
    ("骷髅池塘", 3240, -3420, 2),
    ("卓拉领地", 3300, -480, 1),
    ("雷兽山", 3690, -560, 2),
    ("拉聂尔湿地", 1550, 150, 2),
    ("拉聂尔湾", 4250, 650, 2),
]

CHEST_TYPE_ZH = {
    "TBox_Field_Iron": "铁宝箱",
    "TBox_Field_Stone": "石宝箱",
    "TBox_Field_Wood": "木宝箱",
    "TBox_Field_Enemy": "营地宝箱",
    "TBox_Field_Iron_NoReaction_Aoc": "DLC 隐藏宝箱",
    "TBox_Field_Iron_NoReaction_Aoc_long": "DLC 隐藏宝箱",
    "TBox_Field_Iron_NoReaction": "隐藏铁宝箱",
    "TBox_Field_Stone_NoReaction": "隐藏石宝箱",
    "TBox_Field_Iron_NoReaction_Collabo": "联动宝箱",
    "TBox_Field_Gamble": "沃托里赌博箱",
    "TBox_Field_Iron_GodTree": "德库树宝箱",
}

def classify_drop(drop):
    """Returns (zh_name, rupees, is_gem, is_weapon, is_rare)"""
    if not drop or len(drop) < 2:
        return ("未知宝物", 0, 0, 0, 0)
    code = str(drop[1])
    rupee_map = {
        "PutRupee_Green": ("绿卢比", 1),
        "PutRupee_Blue": ("蓝卢比 (5)", 5),
        "PutRupee_Red": ("红卢比 (20)", 20),
        "PutRupee_Purple": ("紫卢比 (50)", 50),
        "PutRupee_Silver": ("银卢比 (100)", 100),
        "PutRupee_Gold": ("金卢比 (300)", 300),
    }
    for k, (name, val) in rupee_map.items():
        if code.startswith(k):
            return (name, val, 0, 0, 1 if val >= 100 else 0)
    gem_map = {
        "Item_Ore_A": ("钻石", 500, 1),
        "Item_Ore_B": ("红宝石", 210, 1),
        "Item_Ore_C": ("蓝宝石", 260, 1),
        "Item_Ore_D": ("黄玉", 180, 0),
        "Item_Ore_E": ("蛋白石", 60, 0),
        "Item_Ore_F": ("琥珀", 30, 0),
        "Item_Ore_G": ("夜光石", 70, 0),
    }
    for k, (name, val, rare) in gem_map.items():
        if code.startswith(k):
            return (name, val, 1, 0, rare)
    anc_map = {
        "Item_Enemy_30": ("古代核心", 0, 0, 0, 1),
        "Item_Enemy_31": ("巨大古代核心", 0, 0, 0, 1),
        "Item_Enemy_28": ("古代弹簧", 0, 0, 0, 0),
        "Item_Enemy_29": ("古代齿轮", 0, 0, 0, 0),
        "Item_Enemy_27": ("古代螺丝", 0, 0, 0, 0),
        "Item_Enemy_26": ("古代传动轴", 0, 0, 0, 0),
    }
    for k, tup in anc_map.items():
        if code.startswith(k):
            return tup
    arrow_map = {
        "Obj_Arrow_Normal": "木箭",
        "Obj_FireArrow": "火箭",
        "Obj_IceArrow": "冰箭",
        "Obj_ElectricArrow": "电箭",
        "Obj_BombArrow": "炸弹箭",
        "Obj_AncientArrow": "古代箭",
    }
    for k, name in arrow_map.items():
        if code.startswith(k):
            return (name, 0, 0, 0, 1 if "Ancient" in k else 0)
    if code.startswith("Weapon_Sword"):
        return ("单手剑", 0, 0, 1, 0)
    if code.startswith("Weapon_Lsword"):
        return ("双手大剑", 0, 0, 1, 0)
    if code.startswith("Weapon_Spear"):
        return ("长枪", 0, 0, 1, 0)
    if code.startswith("Weapon_Bow"):
        return ("弓箭", 0, 0, 1, 0)
    if code.startswith("Weapon_Shield"):
        return ("盾牌", 0, 0, 1, 0)
    if code.startswith("Armor_"):
        return ("珍稀防具", 0, 0, 0, 1)
    return ("神秘道具", 0, 0, 0, 0)

def point_in_ring(x, z, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, zi = ring[i][0], ring[i][1]
        xj, zj = ring[j][0], ring[j][1]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / (zj - zi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside

def point_in_geom(x, z, geom):
    if geom["type"] == "Polygon":
        return point_in_ring(x, z, geom["coordinates"][0])
    elif geom["type"] == "MultiPolygon":
        for poly in geom["coordinates"]:
            if point_in_ring(x, z, poly[0]):
                return True
    return False

def solve_open_tsp(coords, start_idx, y_weight=1.15, max_2opt=40, do_or_opt=True):
    N = len(coords)
    dx = coords[:, 0:1] - coords[:, 0:1].T
    dz = coords[:, 2:3] - coords[:, 2:3].T
    dist2d = np.hypot(dx, dz)
    if y_weight > 0:
        dy = coords[:, 1:2] - coords[:, 1:2].T
        cost = dist2d + y_weight * np.abs(dy)
    else:
        cost = dist2d

    visited = np.zeros(N, dtype=bool)
    tour = [start_idx]
    visited[start_idx] = True
    curr = start_idx
    for _ in range(N - 1):
        row = cost[curr].copy()
        row[visited] = np.inf
        nxt = int(np.argmin(row))
        tour.append(nxt)
        visited[nxt] = True
        curr = nxt
    tour = np.array(tour, dtype=np.int32)

    for _ in range(max_2opt):
        improved = False
        for i in range(0, N - 2):
            a, b = tour[i], tour[i + 1]
            ab = cost[a, b]
            c_nodes = tour[i + 2 : N - 1]
            d_nodes = tour[i + 3 : N]
            if len(c_nodes) > 0:
                gains = (ab + cost[c_nodes, d_nodes]) - (cost[a, c_nodes] + cost[b, d_nodes])
                best_k = int(np.argmax(gains))
                if gains[best_k] > 1e-5:
                    j = i + 2 + best_k
                    tour[i + 1 : j + 1] = tour[i + 1 : j + 1][::-1]
                    improved = True
                    continue
            last = tour[N - 1]
            if ab - cost[a, last] > 1e-5:
                tour[i + 1 :] = tour[i + 1 :][::-1]
                improved = True
        if not improved:
            break

    if do_or_opt:
        for _ in range(3):
            moved = 0
            for i in range(1, N - 1):
                u, v, w = tour[i - 1], tour[i], tour[i + 1]
                remove_gain = cost[u, v] + cost[v, w] - cost[u, w]
                ins_costs = cost[tour[:-1], v] + cost[v, tour[1:]] - cost[tour[:-1], tour[1:]]
                ins_costs[i - 1] = np.inf
                ins_costs[i] = np.inf
                best_j = int(np.argmin(ins_costs))
                if remove_gain - ins_costs[best_j] > 1e-5:
                    node = tour[i]
                    tour = np.delete(tour, i)
                    insert_pos = best_j + 1 if best_j < i else best_j
                    tour = np.insert(tour, insert_pos, node)
                    moved += 1
            if moved == 0:
                break
        # final 2-opt
        for _ in range(8):
            improved = False
            for i in range(0, N - 2):
                a, b = tour[i], tour[i + 1]
                ab = cost[a, b]
                c_nodes = tour[i + 2 : N - 1]
                d_nodes = tour[i + 3 : N]
                if len(c_nodes) > 0:
                    gains = (ab + cost[c_nodes, d_nodes]) - (cost[a, c_nodes] + cost[b, d_nodes])
                    best_k = int(np.argmax(gains))
                    if gains[best_k] > 1e-5:
                        j = i + 2 + best_k
                        tour[i + 1 : j + 1] = tour[i + 1 : j + 1][::-1]
                        improved = True
            if not improved:
                break
    return tour

def main():
    t0 = time.time()
    raw = json.load(open(os.path.join(DATA_DIR, "chests_raw.json")))
    static = json.load(open(os.path.join(DATA_DIR, "static.json")))
    tower_areas = json.load(open(os.path.join(DATA_DIR, "tower_areas.json")))

    towers = static["markers"]["Tower"]
    area_key_to_name = {}
    for t in towers:
        tx, tz = t["Translate"]["X"], t["Translate"]["Z"]
        tid = t["MessageID"]
        for key, geoms in tower_areas.items():
            if any(point_in_geom(tx, tz, g) for g in geoms):
                area_key_to_name[key] = TOWER_NAMES.get(tid, tid)
                break

    chests = []
    for obj in raw:
        if obj.get("hard_mode") or obj.get("one_hit_mode"):
            continue
        x, y, z = obj["pos"]
        if abs(x) > 5500 or abs(z) > 4500:
            continue
        region = None
        for key, geoms in tower_areas.items():
            if any(point_in_geom(x, z, g) for g in geoms):
                region = area_key_to_name.get(key)
                break
        if not region:
            best_t = min(towers, key=lambda tt: (tt["Translate"]["X"] - x) ** 2 + (tt["Translate"]["Z"] - z) ** 2)
            region = TOWER_NAMES.get(best_t["MessageID"], "海拉鲁")
        best_lm = min(LANDMARKS, key=lambda lm: (lm[1] - x) ** 2 + (lm[2] - z) ** 2)
        drop_name, rupees, is_gem, is_weapon, is_rare = classify_drop(obj.get("drop"))
        chests.append({
            "id": obj["objid"],
            "x": round(x, 1),
            "y": round(y, 1),
            "z": round(z, 1),
            "type": CHEST_TYPE_ZH.get(obj["name"], "宝箱"),
            "drop": drop_name,
            "rupees": rupees,
            "gem": is_gem,
            "weapon": is_weapon,
            "rare": is_rare,
            "region": region,
            "sub": best_lm[0],
        })

    N = len(chests)
    START_POS = (-1132.0, 238.0, 1916.0)
    start_idx = min(range(N), key=lambda i: (chests[i]["x"] - START_POS[0]) ** 2 + (chests[i]["z"] - START_POS[2]) ** 2)

    coords = np.array([[c["x"], c["y"], c["z"]] for c in chests], dtype=np.float64)
    tour = solve_open_tsp(coords, start_idx, y_weight=1.15, max_2opt=45, do_or_opt=True)
    print(f"Chest TSP solved in {time.time()-t0:.1f}s")

    # Build ordered chest array with rich cumulative telemetry
    ordered = []
    cum_dist = 0.0
    cum_climb = 0.0
    cum_rupees = 0
    cum_gems = 0
    cum_weapons = 0

    max_seg_dist = 0.0
    max_seg_idx = 0
    steep_score = 0.0
    steep_idx = 0
    steep_d2 = 0
    steep_dy = 0

    for idx, ti in enumerate(tour):
        c = dict(chests[int(ti)])
        if idx > 0:
            prev = ordered[-1]
            dx_s = c["x"] - prev["x"]
            dy_s = c["y"] - prev["y"]
            dz_s = c["z"] - prev["z"]
            d2 = math.hypot(dx_s, dz_s)
            d3 = math.sqrt(dx_s * dx_s + dy_s * dy_s + dz_s * dz_s)
            cum_dist += d3
            if dy_s > 0:
                cum_climb += dy_s
            if d3 > max_seg_dist:
                max_seg_dist = d3
                max_seg_idx = idx
            if d2 < 95 and abs(dy_s) > 45:
                sc = abs(dy_s) / (d2 + 8.0)
                if sc > steep_score:
                    steep_score = sc
                    steep_idx = idx
                    steep_d2 = int(d2)
                    steep_dy = int(abs(dy_s))
        else:
            d3 = math.sqrt((c["x"] - START_POS[0])**2 + (c["y"] - START_POS[1])**2 + (c["z"] - START_POS[2])**2)
            cum_dist = d3
        cum_rupees += c["rupees"]
        cum_gems += c["gem"]
        cum_weapons += c["weapon"]
        c["idx"] = idx + 1
        c["cum_dist"] = round(cum_dist, 1)
        c["cum_climb"] = round(cum_climb, 1)
        c["cum_rupees"] = cum_rupees
        c["cum_gems"] = cum_gems
        c["cum_weapons"] = cum_weapons
        ordered.append(c)

    everests = cum_climb / 8848.86
    highest = max(ordered, key=lambda c: c["y"])
    low_water_count = sum(1 for c in ordered if c["y"] < 115)
    castle_chests = [c for c in ordered if -580 <= c["x"] <= 80 and -1380 <= c["z"] <= -720]
    eventide_chests = [c for c in ordered if c["x"] > 4200 and c["z"] > 3100]
    iron_count = sum(1 for c in ordered if "铁" in c["type"])

    print(f"Stats: dist={cum_dist/1000:.2f}km, climb={cum_climb:.0f}m ({everests:.2f} Everests), rupees={cum_rupees:,}, gems={cum_gems}, weapons={cum_weapons}")

    # Curated funny + authentic narrative callouts with speed-ramp metadata
    callouts = [
        {
            "at": 1, "duration": 26, "slow": True,
            "tag": "刚睡醒 100 年 · 第一件事先穿裤子",
            "headline": f"离复苏神庙仅 {int(ordered[0]['cum_dist'])} 米 · 开出{ordered[0]['drop']}",
            "accent": f"{int(ordered[0]['cum_dist'])} 米",
        },
        {
            "at": 85, "duration": 42, "slow": False,
            "tag": "磁力抓取器疯狂加班",
            "headline": f"全海拉鲁共 {iron_count} 处铁宝箱需要磁铁吸出",
            "accent": f"{iron_count} 处",
        },
        {
            "at": 260, "duration": 46, "slow": False,
            "tag": "海拉鲁发家致富实录",
            "headline": f"一路折现超 {cum_rupees:,} 卢比 · 武器栏爆满 {cum_weapons // 10} 次",
            "accent": f"{cum_rupees:,} 卢比",
        },
        {
            "at": highest["idx"], "duration": 46, "slow": True,
            "tag": f"全海拉鲁海拔最高点 · {highest['region']}",
            "headline": f"翻越{highest['sub']} · 海拔 {int(highest['y'])} 米",
            "accent": f"{int(highest['y'])} 米",
        },
        {
            "at": max(480, min(880, max_seg_idx)), "duration": 44, "slow": False,
            "tag": "林克受苦指数统计",
            "headline": f"全程累计爬升 {int(cum_climb):,} 米 ≈ 爬了 {everests:.1f} 座珠峰",
            "accent": f"{everests:.1f} 座珠峰",
        },
        {
            "at": 920, "duration": 44, "slow": False,
            "tag": "藏在水底与深谷的隐秘宝藏",
            "headline": f"{low_water_count} 处宝箱沉在河谷与水下",
            "accent": f"{low_water_count} 处",
        },
    ]
    if castle_chests:
        callouts.append({
            "at": castle_chests[len(castle_chests) // 3]["idx"], "duration": 52, "slow": True,
            "tag": "在灾厄盖侬眼皮底下疯狂进货",
            "headline": f"海拉鲁城堡连刮 {len(castle_chests)} 处宝箱，就是不打他",
            "accent": f"{len(castle_chests)} 处",
        })
    if eventide_chests:
        callouts.append({
            "at": eventide_chests[0]["idx"], "duration": 46, "slow": True,
            "tag": "渡海前往荒岛试炼 · 没收全部家当",
            "headline": f"赤手空拳在塞哈特诺岛连开 {len(eventide_chests)} 处宝箱",
            "accent": f"{len(eventide_chests)} 处",
        })
    if steep_idx > 100:
        callouts.append({
            "at": steep_idx, "duration": 44, "slow": False,
            "tag": "地图上的近邻，隔着一面绝壁",
            "headline": f"平面仅隔 {steep_d2} 米，垂直高差达 {steep_dy} 米",
            "accent": f"{steep_dy} 米",
        })

    callouts.sort(key=lambda c: c["at"])
    dedup_callouts = []
    for c in callouts:
        if dedup_callouts and c["at"] - dedup_callouts[-1]["at"] < 55:
            continue
        dedup_callouts.append(c)

    # ===== BONUS FINALE: 1,193 Chests + 900 Koroks = 2,093-node Golden Web! =====
    t1 = time.time()
    koroks = static["markers"]["Korok"]
    all_pts = [[c["x"], c["y"], c["z"]] for c in chests]
    for k in koroks:
        p = k["Translate"]
        all_pts.append([p["X"], p["Y"], p["Z"]])
    all_coords = np.array(all_pts, dtype=np.float64)
    web_tour = solve_open_tsp(all_coords, start_idx, y_weight=0.0, max_2opt=14, do_or_opt=False)
    web_xy = all_coords[web_tour][:, [0, 2]]
    web_dist = float(np.hypot(np.diff(web_xy[:, 0]), np.diff(web_xy[:, 1])).sum()) / 1000.0
    print(f"Bonus 2,093-node Korok+Chest Web solved in {time.time()-t1:.1f}s -> {web_dist:.2f} km")

    # ===== REAL GAME HEIGHTMAP 3D INTRO CROP (Hyrule Castle, 192x192) =====
    # heightmap.png is 3072x3072 covering [-6000, 6000] x [-6000, 6000]
    INTRO_BOUNDS = {"minX": -950, "maxX": 450, "minZ": -1750, "maxZ": -350, "name": "海拉鲁城堡"}
    hm_path = os.path.join(DATA_DIR, "heightmap.png")
    if os.path.exists(hm_path):
        hm = Image.open(hm_path).convert("L")
    else:
        hm = Image.new("L", (3072, 3072), 64)
    px0 = int((INTRO_BOUNDS["minX"] + 6000) / 12000 * 3072)
    px1 = int((INTRO_BOUNDS["maxX"] + 6000) / 12000 * 3072)
    pz0 = int((INTRO_BOUNDS["minZ"] + 6000) / 12000 * 3072)
    pz1 = int((INTRO_BOUNDS["maxZ"] + 6000) / 12000 * 3072)
    GRID = 180
    hm_crop = hm.crop((px0, pz0, px1, pz1)).resize((GRID, GRID), Image.Resampling.BICUBIC)
    hm_arr = np.array(hm_crop, dtype=np.float32)
    # Save cropped heightmap as PNG for instant, crisp loading in Three.js!
    hm_crop.save(os.path.join(DATA_DIR, "castle_hm.png"))

    # Also compute linear scale from heightmap gray [0..255] -> world Y meters using castle chests
    intro_chests = [
        {"x": c["x"], "y": c["y"], "z": c["z"], "idx": c["idx"], "sub": c["sub"]}
        for c in ordered
        if INTRO_BOUNDS["minX"] + 70 <= c["x"] <= INTRO_BOUNDS["maxX"] - 70
        and INTRO_BOUNDS["minZ"] + 70 <= c["z"] <= INTRO_BOUNDS["maxZ"] - 70
    ]

    # Calibrate global heightmap gray -> world Y using all 1,193 chests
    hm_full = np.array(hm, dtype=np.float64)
    cpx = np.clip(((coords[:, 0] + 6000) / 12000 * 3071).astype(int), 0, 3071)
    cpz = np.clip(((coords[:, 2] + 6000) / 12000 * 3071).astype(int), 0, 3071)
    ch_gray = hm_full[cpz, cpx]
    slope_y, intercept_y = np.polyfit(ch_gray, coords[:, 1], 1)
    print(f"Heightmap calibration: Y = {slope_y:.3f} * gray + {intercept_y:.2f}")

    # Simplify Tower Area borders for crisp subtle overlay on 6K map
    borders = []
    for key, geoms in tower_areas.items():
        for g in geoms:
            rings = [g["coordinates"][0]] if g["type"] == "Polygon" else [p[0] for p in g["coordinates"]]
            for ring in rings:
                # Decimate every 6th point
                pts = [[round(p[0]), round(p[1])] for p in ring[::6]]
                if len(pts) >= 4:
                    borders.append(pts)

    out = {
        "meta": {
            "title": "如何一条线开完海拉鲁全部宝箱？",
            "total_chests": N,
            "total_dist_km": round(cum_dist / 1000.0, 2),
            "total_climb_m": round(cum_climb, 0),
            "everests": round(everests, 2),
            "total_rupees": cum_rupees,
            "total_gems": cum_gems,
            "total_weapons": cum_weapons,
            "start_pos": list(START_POS),
            "map_bounds": {"minX": -6000, "maxX": 6000, "minZ": -5000, "maxZ": 5000},
        },
        "callouts": dedup_callouts,
        "labels": [[lm[0], lm[1], lm[2], lm[3]] for lm in LANDMARKS],
        "borders": borders,
        # [x, y, z, cum_dist, cum_climb, cum_rupees, cum_gems, cum_weapons, region, sub, type, drop, rare]
        "chests": [
            [
                c["x"], c["y"], c["z"], c["cum_dist"], c["cum_climb"],
                c["cum_rupees"], c["cum_gems"], c["cum_weapons"],
                c["region"], c["sub"], c["type"], c["drop"], c["rare"],
            ]
            for c in ordered
        ],
        "korokWeb": {
            "count": len(web_tour),
            "dist_km": round(web_dist, 2),
            # Flat interleaved [x0, z0, x1, z1, ...] rounded to int for tiny size
            "pts": [int(round(v)) for pair in web_xy for v in pair],
        },
        "intro3d": {
            "name": INTRO_BOUNDS["name"],
            "minX": INTRO_BOUNDS["minX"],
            "maxX": INTRO_BOUNDS["maxX"],
            "minZ": INTRO_BOUNDS["minZ"],
            "maxZ": INTRO_BOUNDS["maxZ"],
            "grid": GRID,
            "slopeY": round(float(slope_y), 4),
            "interceptY": round(float(intercept_y), 2),
            "hmMin": float(hm_arr.min()),
            "hmMax": float(hm_arr.max()),
            "chests": intro_chests,
        },
    }

    out_path = os.path.join(DATA_DIR, "route_data.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {out_path} ({os.path.getsize(out_path)/1024:.1f} KB)")

if __name__ == "__main__":
    main()
