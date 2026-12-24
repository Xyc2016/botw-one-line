#!/usr/bin/env bash
set -euo pipefail

if [ ! -f .env ]; then
  echo "Error: .env not found. Copy .env.example to .env and fill in your local paths first."
  exit 1
fi

BLENDER="$(python3 -c 'import sys; sys.path.insert(0, "scripts"); from config import get_env; print(get_env("BLENDER_BIN", "blender"))')"

echo "=== [1/5] Fetching public community chest/map metadata (zeldamods) ==="
python3 scripts/fetch_map_and_chests.py

echo "=== [2/5] Solving 3D-aware TSP route (1,193 chests + 900 Koroks) ==="
python3 scripts/build_route.py

echo "=== [3/5] Extracting 3D landmark meshes from local game files ==="
python3 scripts/extract_sbfres.py

echo "=== [4/5] Rendering Blender Cycles 3D flythroughs (+ saving .blend projects) ==="
"$BLENDER" -b --python scripts/blender_render_3d.py -- --save-blend

echo "=== [5/5] Assembling 1080p 24fps master video + -14 LUFS audio mux ==="
python3 scripts/assemble_1080p.py

echo "Done! Output written to renders/hyrule_one_line_full_1080p.mp4"
