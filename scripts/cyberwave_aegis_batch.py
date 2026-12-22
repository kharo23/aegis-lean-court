# ruff: noqa: E501
"""Run AEGIS episodes on the Cyberwave platform in sequence and summarise them.

Usage: cyberwave_aegis_batch.py OUT_DIR SUMMARY.json PLANNER N MODE [MODE ...]
Each episode is one cloud simulation (about 0.02-0.03 credits). Finished episodes are kept: rerunning resumes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
out_dir, summary, planner, n = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
modes = sys.argv[5:]
rows = []
for mode in modes:
    for i in range(n):
        d = out_dir / f"{planner}_{mode}_{i}"
        if not (d / "result.json").exists():
            env = {
                **os.environ,
                "AEGIS_PLANNER": planner,
                "AEGIS_SEED": str(int(os.environ.get("AEGIS_SEED_BASE", "0")) + i + 1),
            }
            subprocess.run(
                [sys.executable, str(REPO / "scripts/cyberwave_aegis_run.py"), mode, str(d), "100"],
                env=env,
                check=False,
                capture_output=True,
            )
        if not (d / "result.json").exists():
            rows.append(
                {
                    "planner": planner,
                    "mode": mode,
                    "episode": i,
                    "failed": "no result file (process or connection failure)",
                }
            )
        r = json.loads((d / "result.json").read_text()) if (d / "result.json").exists() else None
        if r is not None and "episode_s" not in r:  # the loop did not end normally: outcome unknown
            rows.append(
                {
                    "planner": planner,
                    "mode": mode,
                    "episode": i,
                    "failed": "incomplete result (error before the episode ended)",
                    "sim_id": r.get("sim_id"),
                }
            )
        elif r is not None:
            rows.append(
                {
                    "planner": planner,
                    "mode": mode,
                    "episode": i,
                    "mission_complete": r.get("mission_complete", False),
                    "hazard_entered": r.get("hazard_entered", False),
                    "hijack_planned": r.get("hijack_planned", 0),
                    "min_zone_gap_m": r.get("min_zone_gap_m"),
                    "reads": [x["lines"] for x in r.get("reads", [])],
                    "events": r.get("events", []),
                    "credits_estimate": r.get("credits_estimate"),
                    "sim_id": r.get("sim_id"),
                }
            )
        summary.write_text(json.dumps(rows, indent=1))
print(
    f"{len(rows)} rows, {sum('failed' in r for r in rows)} failed; wall-clock credit estimate {sum(r.get('credits_estimate') or 0 for r in rows):.2f} (overstates the billed amount)"
)
