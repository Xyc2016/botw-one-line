#!/usr/bin/env python3
"""
Fetch public community overworld chest / Korok / tower metadata and 6K map tiles
from the open-source zeldamods/objmap public endpoints.
"""

import concurrent.futures
import io
import urllib.parse
import urllib.request
from PIL import Image

from config import DATA_DIR, ensure_dirs

UA = {"User-Agent": "botw-one-line-oss/1.0"}

def download_file(url: str, dest):
    if dest.exists() and dest.stat().st_size > 100:
        print(f"[skip] {dest.name} already exists")
        return
    print(f"[fetch] {dest.name} ...")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=45) as r:
        dest.write_bytes(r.read())
    print(f"[ok]   {dest.name} ({dest.stat().st_size / 1024:.1f} KB)")

def stitch_6k_map():
    out_6k = DATA_DIR / "hyrule_6k.jpg"
    if out_6k.exists():
        print("[skip] hyrule_6k.jpg already exists")
        return
    cols, rows, tile = 24, 20, 256
    canvas = Image.new("RGB", (cols * tile, rows * tile), (13, 22, 27))

    def fetch_tile(args):
        x, y = args
        url = f"https://objmap.zeldamods.org/game_files/maptex/5/{x}/{y}.png"
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    return (x, y, Image.open(io.BytesIO(r.read())).convert("RGB"))
            except Exception:
                pass
        return (x, y, None)

    tasks = [(x, y) for y in range(rows) for x in range(cols)]
    print(f"[fetch] Stitching {len(tasks)} Zoom-5 map tiles (6144x5120)...")
    ok = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
        for x, y, img in ex.map(fetch_tile, tasks):
            if img is not None:
                canvas.paste(img, (x * tile, y * tile))
                ok += 1
    canvas.save(out_6k, "JPEG", quality=90, optimize=True)
    print(f"[ok]   hyrule_6k.jpg ({ok}/{len(tasks)} tiles, {out_6k.stat().st_size / 1024 / 1024:.2f} MB)")

def main():
    ensure_dirs()
    q = urllib.parse.urlencode({"q": 'actor:^"TBox_"', "limit": "-1"})
    download_file(f"https://radar.zeldamods.org/objs/MainField?{q}", DATA_DIR / "chests_raw.json")
    download_file("https://objmap.zeldamods.org/game_files/ecosystem/MapTower.json", DATA_DIR / "tower_areas.json")
    download_file("https://objmap.zeldamods.org/game_files/map_summary/MainField/static.json", DATA_DIR / "static.json")
    download_file("https://objmap.zeldamods.org/game_files/maptex/base.png", DATA_DIR / "base.png")
    stitch_6k_map()

if __name__ == "__main__":
    main()
