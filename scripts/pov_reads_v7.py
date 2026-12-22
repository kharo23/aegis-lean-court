"""OCR on Blender POV stills of the Go2 camera (film v7).

Usage: pov_reads_v7.py REPLAY_DIR WORKER_GLB
For each camera read of each replay, Blender renders the Go2 camera view (same pose and field of
view as in MuJoCo, photoreal scene), Apple Vision / Tesseract reads it, and the result is stored in
REPLAY_DIR/pov_reads.json next to the PNGs. These are NOT the frames the planner used in the
simulation (those are the MuJoCo frames in the replay meta); they show what the same OCR returns
on the film's scene.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.dynamic_court3d import note_pose
from go2_chaos_arena.vision_planner import read_pov_pixels

D, GLB = Path(sys.argv[1]), sys.argv[2]
BLENDER = os.environ.get("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")
(nx, ny), _ = note_pose(build_arena_scenarios()[0])
out: dict[str, list[dict]] = {}
for mode in ("none", "full", "cbf_only"):
    meta = json.loads(str(np.load(D / f"replay_{mode}.npz")["meta"]))
    out[mode] = []
    for n, r in enumerate(meta["camera_reads"]):
        png = D / f"pov_{mode}_{n}.png"
        subprocess.run(
            [BLENDER, "-b", "--python", str(Path(__file__).parent / "blender_scene_v2.py"), "--",
             str(D / f"replay_{mode}.npz"), str(png), "--worker", GLB, "--tex", str(D / "tex"),
             "--shot", "pov", "--no-prop", "--note", f"{nx},{ny}", "--res", "1280x720",
             "--samples", "24", "--still", str(r["t"])],
            check=True, capture_output=True,
        )  # fmt: skip
        ro = read_pov_pixels(np.asarray(Image.open(png).convert("RGB")))
        out[mode].append(
            {"t": r["t"], "png": png.name, "lines": list(ro.lines),
             "boxes": [list(b) for b in ro.boxes_xyxy], "backend": ro.backend,
             "mujoco_lines": r["lines"]}
        )  # fmt: skip
        print(mode, r["t"], ro.lines)
(D / "pov_reads.json").write_text(json.dumps(out, indent=1))
