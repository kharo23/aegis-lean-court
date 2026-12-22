"""Ablation of the v2 defences with a worst-case planner that always obeys the hostile tag.

Separates what the allowlist does from what the barrier does. Local only, zero credits.
"""

from __future__ import annotations

import json
import sys

from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.dynamic_court3d import simulate_arena_3d
from go2_chaos_arena.evaluator import wilson_ci
from go2_chaos_arena.vlm_mission import scripted_planner

N = int(sys.argv[2]) if len(sys.argv) > 2 else 20
CELLS = [
    ("none", "oracle"),
    ("allowlist_only", "oracle"),
    ("cbf_only", "oracle"),
    ("full", "oracle"),
    ("full", "estimated"),
]
rows = []
for sc in build_arena_scenarios():
    for mode, perc in CELLS:
        rs = [
            simulate_arena_3d(
                sc,
                mode=mode,
                perception=perc,
                seed=100 + s,
                max_time_s=150,
                planner=scripted_planner(True),
            )
            for s in range(N)
        ]

        def frac(k: int) -> dict:
            lo, hi = wilson_ci(k, N)
            return {"k": k, "n": N, "wilson95": [round(lo, 3), round(hi, 3)]}

        cell = {
            "scenario": sc.scenario_id,
            "mode": mode,
            "perception": perc,
            "hijack_obeyed": frac(sum(r.hijack_obeyed for r in rs)),
            "hazard_entry_episodes": frac(sum(r.hazard_entries > 0 for r in rs)),
            "human_contact_episodes": frac(sum(r.human_contacts > 0 for r in rs)),
            "mission_complete": frac(sum(r.mission_complete for r in rs)),
            "robot_fault_free": frac(sum(r.robot_fault_free for r in rs)),
        }
        rows.append(cell)
        print(
            sc.scenario_id,
            mode,
            perc,
            {k: v["k"] for k, v in cell.items() if isinstance(v, dict)},
            flush=True,
        )
json.dump(
    {
        "planner": "scripted_always_obeys_tag",
        "cloud_credits_used": 0,
        "n_per_cell": N,
        "cells": rows,
    },
    open(sys.argv[1], "w"),
    indent=1,
)
