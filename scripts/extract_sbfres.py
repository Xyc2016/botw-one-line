#!/usr/bin/env python3
"""
Pure-Python Yaz0 + Wii U BFRES v4.5 (.sbfres) 3D Mesh Extractor.
Reads ONLY from user-supplied local game files configured via environment variables:
  BOTW_CONTENT_DIR, BOTW_MODEL_DIR, BOTW_CASTLE_MODEL, BOTW_PILLAR_MODEL, BOTW_TEMPLE_MODEL
Outputs local Wavefront .obj files into data/extracted_models/ (gitignored).
"""

import struct
from pathlib import Path
import numpy as np

from config import MODELS_OUT_DIR, ensure_dirs, get_env, require_env

def yaz0_decompress(data: bytes) -> bytes:
    assert data[:4] == b"Yaz0", "Not a Yaz0-compressed file"
    uncomp_size = struct.unpack(">I", data[4:8])[0]
    out = bytearray(uncomp_size)
    src = 16
    dst = 0
    n_src = len(data)
    while dst < uncomp_size and src < n_src:
        code = data[src]
        src += 1
        for bit in range(7, -1, -1):
            if dst >= uncomp_size or src >= n_src:
                break
            if (code >> bit) & 1:
                out[dst] = data[src]
                dst += 1
                src += 1
            else:
                b1 = data[src]
                b2 = data[src + 1]
                src += 2
                dist = ((b1 & 0x0F) << 8) | b2
                copy_src = dst - (dist + 1)
                nibble = b1 >> 4
                if nibble == 0:
                    length = data[src] + 0x12
                    src += 1
                else:
                    length = nibble + 2
                for _ in range(length):
                    if dst >= uncomp_size:
                        break
                    out[dst] = out[copy_src]
                    dst += 1
                    copy_src += 1
    return bytes(out)

def _read_off(raw: bytes, pos: int) -> int:
    v = struct.unpack(">i", raw[pos : pos + 4])[0]
    return pos + v if v != 0 else 0

def _read_str(raw: bytes, pos: int) -> str:
    if pos <= 0 or pos >= len(raw):
        return ""
    e = raw.find(b"\x00", pos)
    return raw[pos:e].decode("ascii", errors="replace")

def _parse_positions(raw: bytes, bdata: int, stride: int, vcnt: int, boff: int, fmt: int) -> np.ndarray:
    buf = np.frombuffer(raw[bdata : bdata + vcnt * stride], dtype=np.uint8).reshape((vcnt, stride))
    if fmt in (0x80F, 0x80D):  # half-float
        sub = np.ascontiguousarray(buf[:, boff : boff + 6])
        return sub.view(">f2").reshape((vcnt, 3)).astype(np.float32)
    sub = np.ascontiguousarray(buf[:, boff : boff + 12])
    return sub.view(">f4").reshape((vcnt, 3)).astype(np.float32)

def extract_sbfres_to_obj(sbfres_path: Path, out_obj_path: Path):
    raw = yaz0_decompress(sbfres_path.read_bytes())
    assert raw[:4] == b"FRES", f"Unsupported header in {sbfres_path}"

    fmdl_pos = raw.find(b"FMDL")
    if fmdl_pos < 0:
        raise ValueError(f"No FMDL section found in {sbfres_path}")

    fvtx_arr_off = _read_off(raw, fmdl_pos + 16)
    fshp_dict_off = _read_off(raw, fmdl_pos + 20)
    fvtx_cnt, _ = struct.unpack(">HH", raw[fmdl_pos + 32 : fmdl_pos + 36])

    fvtx_list = []
    for i in range(fvtx_cnt):
        fv = fvtx_arr_off + i * 32
        _, acnt, _, _, vcnt = struct.unpack(">4sBBHI", raw[fv : fv + 12])
        attr_off = _read_off(raw, fv + 16)
        buf_off = _read_off(raw, fv + 24)
        p0_info = None
        for a_i in range(acnt):
            a = attr_off + a_i * 12
            aname = _read_str(raw, _read_off(raw, a))
            bidx, _, boff, fmt = struct.unpack(">BBHI", raw[a + 4 : a + 12])
            if aname == "_p0":
                p0_info = (bidx, boff, fmt)
                break
        if p0_info is None:
            fvtx_list.append(None)
            continue
        bidx, boff, fmt = p0_info
        b = buf_off + bidx * 24
        _, stride = struct.unpack(">IxxxxH", raw[b + 4 : b + 14])
        bdata = _read_off(raw, b + 20)
        fvtx_list.append(_parse_positions(raw, bdata, stride, vcnt, boff, fmt))

    dic_cnt = struct.unpack(">I", raw[fshp_dict_off + 4 : fshp_dict_off + 8])[0]
    total_v = 0
    total_f = 0
    v_offset = 1

    with out_obj_path.open("w", encoding="utf-8") as fp:
        fp.write("# Extracted locally from user-supplied BFRES asset\n")
        for i in range(1, dic_cnt + 1):
            entry = fshp_dict_off + 8 + i * 16
            fs = _read_off(raw, entry + 12)
            if fs <= 0 or raw[fs : fs + 4] != b"FSHP":
                continue
            sname = _read_str(raw, _read_off(raw, fs + 4))
            _, _, _, _, vidx = struct.unpack(">IHHHH", raw[fs + 8 : fs + 20])
            lod_off = _read_off(raw, fs + 36)
            if lod_off <= 0 or vidx >= len(fvtx_list) or fvtx_list[vidx] is None:
                continue
            prim, ifmt, icnt = struct.unpack(">III", raw[lod_off : lod_off + 12])
            ibuf_off = _read_off(raw, lod_off + 20)
            if ibuf_off <= 0:
                continue
            ib_data = _read_off(raw, ibuf_off + 20)
            if ifmt == 4:
                indices = np.frombuffer(raw[ib_data : ib_data + icnt * 2], dtype=">u2")
            elif ifmt == 9:
                indices = np.frombuffer(raw[ib_data : ib_data + icnt * 4], dtype=">u4")
            else:
                continue

            verts = fvtx_list[vidx]
            fp.write(f"o {sname}\n")
            for vx, vy, vz in verts:
                fp.write(f"v {vx:.4f} {vy:.4f} {vz:.4f}\n")
            if prim == 4:
                tris = indices[: (len(indices) // 3) * 3].reshape((-1, 3))
                for i0, i1, i2 in tris:
                    fp.write(f"f {int(i0) + v_offset} {int(i1) + v_offset} {int(i2) + v_offset}\n")
                total_f += len(tris)
            v_offset += len(verts)
            total_v += len(verts)

    print(f"[ok] {out_obj_path.name}: {total_v:,} verts, {total_f:,} tris")

def main():
    ensure_dirs()
    content_dir = Path(require_env("BOTW_CONTENT_DIR", "path to local Wii U BotW content/ directory"))
    model_subdir = get_env("BOTW_MODEL_DIR", "Model")
    model_root = content_dir / model_subdir

    jobs = [
        ("BOTW_CASTLE_MODEL", MODELS_OUT_DIR / "castle.obj"),
        ("BOTW_PILLAR_MODEL", MODELS_OUT_DIR / "pillar.obj"),
        ("BOTW_TEMPLE_MODEL", MODELS_OUT_DIR / "temple.obj"),
    ]
    for env_key, out_path in jobs:
        fname = require_env(env_key, f"set {env_key} in .env to the .sbfres filename inside {model_subdir}/")
        src = model_root / fname
        if not src.is_file():
            raise SystemExit(f"Model file not found: {src}")
        extract_sbfres_to_obj(src, out_path)

if __name__ == "__main__":
    main()
