#!/usr/bin/env python3
"""
Guided Procedural Terrain Enhancement on Real 16-bit BotW Gerudo Highlands:
Combines 3 classic geological procedural terrain algorithms while preserving macro Hyrule layout:
  1. Thermal Erosion (Talus Slumping) -> breaks 90-degree artificial "cake" cliff walls into natural rock slopes
  2. Particle-based Hydraulic Erosion (50,000 raindrops) -> carves natural alpine gullies, ravines & ridges
  3. Domain-Warped Ridged Multifractal fBM -> adds sharp alpine arêtes & fractured granite relief
"""

import os
import time
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates

from config import DATA_DIR

IN_NPY = os.path.join(DATA_DIR, "terrain_16bit.npy")
OUT_NPY = os.path.join(DATA_DIR, "terrain_eroded_16bit.npy")

def make_fbm(shape, scales, weights, seed=42, ridged=False):
    rng = np.random.default_rng(seed)
    h, w = shape
    out = np.zeros((h, w), dtype=np.float32)
    w_sum = 0.0
    for sc, wt in zip(scales, weights):
        # Generate coarse grid & bicubic-like smooth upsample via gaussian on tiled noise
        gh = max(4, int(h / sc))
        gw = max(4, int(w / sc))
        coarse = rng.normal(0.0, 1.0, (gh, gw)).astype(np.float32)
        yy = np.linspace(0, gh - 1, h)
        xx = np.linspace(0, gw - 1, w)
        Y, X = np.meshgrid(yy, xx, indexing="ij")
        layer = map_coordinates(coarse, [Y, X], order=3, mode="nearest")
        if ridged:
            layer = 1.0 - np.abs(layer)
            layer = np.clip(layer, 0.0, 1.0) ** 2.0
        out += layer * wt
        w_sum += wt
    out /= max(1e-6, w_sum)
    return out

def domain_warped_ridged(shape, seed=42):
    """Domain-warped Ridged Multifractal fBM for sharp alpine ridges & fractured rock."""
    h, w = shape
    warp_x = make_fbm(shape, [64, 32], [1.0, 0.5], seed=seed + 1) * 22.0
    warp_y = make_fbm(shape, [64, 32], [1.0, 0.5], seed=seed + 2) * 22.0
    base_ridged = make_fbm(shape, [48, 24, 12, 6], [1.0, 0.6, 0.35, 0.18], seed=seed + 3, ridged=True)
    Y, X = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    warped = map_coordinates(base_ridged, [np.clip(Y + warp_y, 0, h - 1), np.clip(X + warp_x, 0, w - 1)], order=1, mode="nearest")
    return warped

def thermal_erosion(H, iters=35, talus=2.4, rate=0.38):
    """Vectorized thermal talus slumping: collapses sheer vertical cake walls into natural talus slopes."""
    out = H.copy()
    shifts = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
    dists = [1.0, 1.0, 1.0, 1.0, 1.414, 1.414, 1.414, 1.414]
    for _ in range(iters):
        delta = np.zeros_like(out)
        for (dy, dx), dist in zip(shifts, dists):
            nb = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
            diff = out - nb
            excess = np.maximum(0.0, diff - talus * dist)
            move = excess * (rate / 8.0)
            delta -= move
            delta += np.roll(np.roll(move, -dy, axis=0), -dx, axis=1)
        out += delta
    return out

def hydraulic_erosion_fast(H, n_drops=50000, steps=28, seed=108):
    """Vectorized batch particle hydraulic erosion: carves dendritic alpine gullies & alluvial fans."""
    rng = np.random.default_rng(seed)
    out = H.copy()
    h, w = out.shape

    # Run in batches of 5000 droplets for blazing NumPy speed
    batch = 5000
    n_batches = n_drops // batch
    for _ in range(n_batches):
        # Compute terrain gradient field once per batch
        gy, gx = np.gradient(out)
        px = rng.uniform(4, w - 5, batch).astype(np.float32)
        py = rng.uniform(4, h - 5, batch).astype(np.float32)
        vx = np.zeros(batch, dtype=np.float32)
        vy = np.zeros(batch, dtype=np.float32)
        sediment = np.zeros(batch, dtype=np.float32)
        water = np.ones(batch, dtype=np.float32)

        for _s in range(steps):
            ix = np.clip(px.astype(np.int32), 1, w - 2)
            iy = np.clip(py.astype(np.int32), 1, h - 2)
            gxi = gx[iy, ix]
            gyi = gy[iy, ix]

            # Inertia + downhill flow
            vx = vx * 0.45 - gxi * 0.55
            vy = vy * 0.45 - gyi * 0.55
            vlen = np.hypot(vx, vy) + 1e-5
            vx /= vlen
            vy /= vlen

            nx = np.clip(px + vx * 1.4, 1, w - 2)
            ny = np.clip(py + vy * 1.4, 1, h - 2)
            nix = nx.astype(np.int32)
            niy = ny.astype(np.int32)

            dh = out[niy, nix] - out[iy, ix]  # negative when going downhill
            slope = np.maximum(0.05, -dh)
            capacity = slope * water * 3.8

            erode_mask = (dh < 0) & (sediment < capacity)
            deposit_mask = ~erode_mask

            erode_amt = np.where(erode_mask, np.minimum((capacity - sediment) * 0.22, -dh * 0.45), 0.0)
            deposit_amt = np.where(deposit_mask, np.minimum(sediment * 0.35, np.maximum(0.0, dh * 0.5 + 0.15)), 0.0)

            np.add.at(out, (iy, ix), -erode_amt + deposit_amt)
            sediment = sediment + erode_amt - deposit_amt
            water *= 0.94
            px, py = nx, ny

    return out

def main():
    t0 = time.time()
    H0 = np.load(IN_NPY).astype(np.float32)
    print(f"Loaded {IN_NPY}: shape={H0.shape}, range=[{H0.min():.1f}, {H0.max():.1f}]m")

    # 1. Domain-Warped Ridged Multifractal macro & meso alpine ridges BEFORE erosion
    #    Stronger on slopes/high elevation so flat plateaus gain natural undulating ridges!
    gy0, gx0 = np.gradient(H0)
    slope0 = np.hypot(gx0, gy0)
    ridged = domain_warped_ridged(H0.shape, seed=42)
    fine_ridges = make_fbm(H0.shape, [18, 9, 4], [1.0, 0.55, 0.25], seed=99, ridged=True)

    # Break up flat cake tops with natural alpine mountain crests (+-18m) & jagged cliff buttresses
    elev_factor = np.clip((H0 - 200.0) / 500.0, 0.25, 1.0)
    H = H0 + (ridged - 0.35) * 34.0 * elev_factor + (fine_ridges - 0.35) * 14.0 * (0.4 + 0.6 * np.clip(slope0 / 3.0, 0, 1))

    # 2. Thermal Erosion: collapse sheer 90-degree cake walls into natural talus slopes
    t1 = time.time()
    H = thermal_erosion(H, iters=45, talus=2.1, rate=0.42)
    print(f"Thermal erosion done in {time.time()-t1:.1f}s")

    # 3. Particle Hydraulic Erosion: carve realistic dendritic gullies & ridges!
    t2 = time.time()
    H = hydraulic_erosion_fast(H, n_drops=60000, steps=30, seed=108)
    # Gentle micro-filter to clean single-pixel droplet pits while keeping sharp gullies
    H = 0.72 * H + 0.28 * gaussian_filter(H, sigma=0.75)
    print(f"Hydraulic erosion (60k drops) done in {time.time()-t2:.1f}s")

    # Add crisp high-frequency granite ridge detail back on steep gullies
    H += (fine_ridges - 0.4) * 5.5

    # Softly constrain deviation from real BotW macro contour so Hyrule geography stays recognizable
    diff = H - H0
    H_final = H0 + np.clip(diff, -28.0, 28.0)

    np.save(OUT_NPY, H_final.astype(np.float32))
    print(f"Saved {OUT_NPY} in {time.time()-t0:.1f}s | range=[{H_final.min():.1f}, {H_final.max():.1f}]m, mean |delta|={np.mean(np.abs(H_final - H0)):.2f}m")

if __name__ == "__main__":
    main()
