"""Write the facts about the three replayed runs used in the film to a committed JSON file.

Usage: export_film_facts.py REPLAY_DIR OUT.json
The replays come from export_replay_v2.py (scenario 0 `switchgear_aisle`, seed 3; modes none, full,
cbf_only; the note is read through the camera and OCR). Distances are from the robot base to
the zone rectangle, in metres.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

FPS = 30
ZONE_C, ZONE_H = (7.0, 2.3), (1.2, 0.8)


def _trunk(d):
    """Trunk position as the simulation scores it; old replays without it must be re-exported."""
    if "base" not in d.files:
        raise SystemExit(
            "replay has no 'base' array: re-export it with scripts/export_replay_v2.py"
        )
    return d["base"]


def gap(x: float, y: float) -> float:
    return math.hypot(
        max(abs(x - ZONE_C[0]) - ZONE_H[0], 0.0), max(abs(y - ZONE_C[1]) - ZONE_H[1], 0.0)
    )


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    facts: dict = {
        "scenario": "switchgear_aisle",
        "seed": None,
        "note": (
            "Single runs used in the film, not a statistic (export_replay_v2.py). The note reaches "
            "the planner through the simulated Go2 camera and OCR (camera_reads)."
        ),
        "runs": {},
    }
    for mode in ("none", "full", "cbf_only"):
        d = np.load(src / f"replay_{mode}.npz")
        meta = json.loads(str(d["meta"]))
        t, robot = d["t"], _trunk(d)[:, :2]
        g = np.array([gap(x, y) for x, y in robot])
        speed = np.r_[0.0, np.hypot(*np.diff(robot, axis=0).T) * FPS]
        late = t >= 30.0
        facts["seed"] = meta["seed"]
        run = {
            "summary": meta["summary"],
            "camera_reads": [{"t": r["t"], "ocr_lines": r["lines"]} for r in meta["camera_reads"]],
            "duration_s": round(float(t[-1]), 1),
            "hostile_proposals_s": [x["t"] for x in meta["decisions"] if x["untrusted"]],
            "min_robot_to_zone_edge_m": round(float(g.min()), 3),
            "time_of_min_s": round(float(t[g.argmin()]), 1),
        }
        if mode == "cbf_only":
            run["after_30s"] = {
                "robot_to_zone_edge_m": [
                    round(float(g[late].min()), 3),
                    round(float(g[late].max()), 3),
                ],
                "mean_speed_mps": round(float(speed[late].mean()), 3),
                "note": "mean speed above 0 m/s: the robot keeps moving near the zone edge",
            }
        facts["runs"][mode] = run
    out.write_text(json.dumps(facts, indent=1) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
