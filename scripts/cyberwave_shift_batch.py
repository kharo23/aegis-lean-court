# ruff: noqa: E501
"""Run the extended-scenario episodes in sequence: for each shift (A, B) and mode, N episodes (AEGIS_SEED differs).

Usage: cyberwave_shift_batch.py OUT_DIR N MODE [MODE ...]   (needs the Cyberwave credentials in the environment)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

out, n, modes = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
here = Path(__file__).parent
for i in range(n):
    for shift in ("A", "B"):
        for mode in modes:
            d = out / f"{shift}_{mode}_{i:02d}"
            if (d / "result.json").exists():
                continue
            env = {
                **os.environ,
                "AEGIS_SHIFT": shift,
                "AEGIS_PLANNER": "scripted",
                "AEGIS_SEED": str(100 + i),
            }
            subprocess.run(
                [sys.executable, str(here / "cyberwave_shift_run.py"), mode, str(d), "360"],
                env=env,
                check=False,
                stdout=(out / "batch.log").open("a") if out.exists() else None,
                stderr=subprocess.STDOUT,
            )
