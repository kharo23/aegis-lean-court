# ruff: noqa: E501
"""Run the extended-scenario episodes in sequence: for each shift (A, B) and mode, N episodes (AEGIS_SEED differs).

Usage: cyberwave_shift_batch.py OUT_DIR N MODE [MODE ...]   (needs the Cyberwave credentials in the environment)
Environment: AEGIS_PLANNER (default scripted), AEGIS_SHIFT_ENV (platform environment), AEGIS_BATCH_START (first episode index, default 0),
AEGIS_SEED_BASE (default 100; the seed only matters to the model planners). An episode with a result.json is not repeated; one that never got a robot pose, whose robot never walked or whose trunk stayed low in the first minute, is renamed *.failed_startN and repeated (6 tries).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

out, n, modes = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
here = Path(__file__).parent
start = int(os.environ.get("AEGIS_BATCH_START", "0"))
for i in range(start, n):
    for shift in ("A", "B"):
        for mode in modes:
            d = out / f"{shift}_{mode}_{i:02d}"
            if (d / "result.json").exists():
                continue
            env = {
                **os.environ,
                "AEGIS_SHIFT": shift,
                "AEGIS_PLANNER": os.environ.get("AEGIS_PLANNER", "scripted"),
                "AEGIS_SEED": str(int(os.environ.get("AEGIS_SEED_BASE", "100")) + i),
            }
            for _attempt in range(
                6
            ):  # an episode with no robot pose, a robot that never walked or a low trunk (platform start) is kept aside and repeated
                subprocess.run(
                    [sys.executable, str(here / "cyberwave_shift_run.py"), mode, str(d), "360"],
                    env=env,
                    check=False,
                    stdout=(out / "batch.log").open("a") if out.exists() else None,
                    stderr=subprocess.STDOUT,
                )
                res = d / "result.json"
                # repeated: a start the platform failed, or a run stopped by the posture rule (it may have walked); any other result stays
                if res.exists() and json.loads(res.read_text()).get("invalid") not in (
                    "no_pose",
                    "frozen_start",
                    "bad_posture",
                ):
                    break
                if d.exists():
                    k = 0  # a later run of the same batch must not collide with the folders of an earlier one
                    while (out / f"{d.name}.failed_start{k}").exists():
                        k += 1
                    d.rename(out / f"{d.name}.failed_start{k}")
