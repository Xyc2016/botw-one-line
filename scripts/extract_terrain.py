#!/usr/bin/env python3
"""
Optional: Extract 16-bit lossless terrain heightfield from user-supplied local Wii U BotW
TSCB + Yaz0/SARC .hght.sstera tiles configured via environment variables:
  BOTW_CONTENT_DIR, BOTW_TERRAIN_TSCB, BOTW_TERRAIN_TILES_DIR
"""

import struct
from pathlib import Path
import numpy as np

from config import DATA_DIR, ensure_dirs, get_env, require_env
from extract_sbfres import yaz0_decompress

def parse_sarc(raw: bytes) -> dict:
    assert raw[:4] == b"SARC"
    doff = struct.unpack(">I", raw[12:16])[0]
    assert raw[20:24] == b"SFAT"
    node_count = struct.unpack(">H", raw[26:28])[0]
    sfnt_off = 20 + 12 + node_count * 16
    assert raw[sfnt_off : sfnt_off + 4] == b"SFNT"
    str_base = sfnt_off + 8
    files = {}
    for i in range(node_count):
        n_off = 32 + i * 16
        name_hash, name_attr, d_start, d_end = struct.unpack(">IIII", raw[n_off : n_off + 16])
        if name_attr & 0x01000000:
            s_off = str_base + (name_attr & 0x00FFFFFF) * 4
            s_end = raw.find(b"\x00", s_off)
            fname = raw[s_off:s_end].decode("ascii", errors="replace")
        else:
            fname = f"{name_hash:08X}"
        files[fname] = raw[doff + d_start : doff + d_end]
    return files

def parse_tscb(path: Path):
    b = path.read_bytes()
    _, _, _, _, wscale, hscale, _, acnt = struct.unpack(">4sIIIffII", b[:32])
    base_area_table = 48 + struct.unpack(">I", b[48:52])[0]
    areas = []
    for i in range(acnt):
        pos = base_area_table + i * 4
        aoff = pos + struct.unpack(">I", b[pos : pos + 4])[0]
        x, z, sz = struct.unpack(">fff", b[aoff : aoff + 12])
        frel = struct.unpack(">I", b[aoff + 32 : aoff + 36])[0]
        foff = aoff + 32 + frel
        end = b.find(b"\x00", foff)
        fname = b[foff:end].decode("ascii", errors="replace")
        areas.append({"cx": x * wscale, "cz": z * wscale, "size": sz * wscale, "fname": fname})
    return wscale, hscale, areas

def extract_region(min_x: float, max_x: float, min_z: float, max_z: float, out_res: int = 768) -> Path:
    ensure_dirs()
    content_dir = Path(require_env("BOTW_CONTENT_DIR", "path to local Wii U BotW content/ directory"))
    tscb_path = content_dir / require_env("BOTW_TERRAIN_TSCB", "relative path to terrain .tscb inside content/")
    tiles_dir = content_dir / require_env("BOTW_TERRAIN_TILES_DIR", "relative path to terrain tile directory inside content/")

    _, hscale, areas = parse_tscb(tscb_path)
    sarc_cache: dict[str, dict] = {}

    def load_tile(fname: str):
        tid = int(fname, 16)
        base_hex = f"{(tid & ~3):010X}"
        if base_hex not in sarc_cache:
            p = tiles_dir / f"{base_hex}.hght.sstera"
            sarc_cache[base_hex] = parse_sarc(yaz0_decompress(p.read_bytes())) if p.is_file() else {}
        h_bytes = sarc_cache[base_hex].get(f"{fname}.hght")
        if h_bytes is None or len(h_bytes) < 256 * 256 * 2:
            return None
        return np.frombuffer(h_bytes[: 256 * 256 * 2], dtype="<u2").reshape((256, 256)).astype(np.float32) * (hscale / 65535.0)

    grid_h = np.full((out_res, out_res), np.nan, dtype=np.float32)
    xs = np.linspace(min_x, max_x, out_res)
    zs = np.linspace(min_z, max_z, out_res)

    for lod_sz in [16000.0, 8000.0, 4000.0, 2000.0, 1000.0, 500.0, 250.0]:
        hits = [
            a for a in areas
            if abs(a["size"] - lod_sz) < 1.0
            and a["cx"] + a["size"] * 0.5 >= min_x and a["cx"] - a["size"] * 0.5 <= max_x
            and a["cz"] + a["size"] * 0.5 >= min_z and a["cz"] - a["size"] * 0.5 <= max_z
        ]
        for a in hits:
            tile = load_tile(a["fname"])
            if tile is None:
                continue
            x0, x1 = a["cx"] - a["size"] * 0.5, a["cx"] + a["size"] * 0.5
            z0, z1 = a["cz"] - a["size"] * 0.5, a["cz"] + a["size"] * 0.5
            ix_m = np.where((xs >= x0) & (xs <= x1))[0]
            iz_m = np.where((zs >= z0) & (zs <= z1))[0]
            if len(ix_m) == 0 or len(iz_m) == 0:
                continue
            u = (xs[ix_m] - x0) / a["size"] * 255.0
            v = (zs[iz_m] - z0) / a["size"] * 255.0
            u0 = np.clip(np.floor(u).astype(int), 0, 254)
            v0 = np.clip(np.floor(v).astype(int), 0, 254)
            fu, fv = (u - u0)[None, :], (v - v0)[:, None]
            sampled = (
                tile[np.ix_(v0, u0)] * (1 - fu) * (1 - fv)
                + tile[np.ix_(v0, u0 + 1)] * fu * (1 - fv)
                + tile[np.ix_(v0 + 1, u0)] * (1 - fu) * fv
                + tile[np.ix_(v0 + 1, u0 + 1)] * fu * fv
            )
            grid_h[np.ix_(iz_m, ix_m)] = sampled

    out_path = DATA_DIR / "terrain_16bit.npy"
    np.save(out_path, grid_h)
    print(f"[ok] Saved {out_path} ({grid_h.shape}, range=[{np.nanmin(grid_h):.1f}, {np.nanmax(grid_h):.1f}]m)")
    return out_path

if __name__ == "__main__":
    extract_region(-4650.0, -3150.0, 250.0, 1750.0)
