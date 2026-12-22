"""Held-out check: gains tuned on chaser seeds 0-11.

Evaluates on new seeds (100+) and on changed layouts.
"""

from __future__ import annotations

import dataclasses
import json
import sys

from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.dynamic_cbf import StaticHazardZone
from go2_chaos_arena.dynamic_court3d import simulate_arena_3d
from go2_chaos_arena.evaluator import wilson_ci
from go2_chaos_arena.vlm_mission import scripted_planner

sc3 = build_arena_scenarios()
ch = sc3[2]


def reflect(f, name):
    return dataclasses.replace(
        ch,
        scenario_id=name,
        robot_start=f(ch.robot_start),
        mission=tuple(f(p) for p in ch.mission),
        humans=tuple(
            dataclasses.replace(h, waypoints=tuple(f(p) for p in h.waypoints)) for h in ch.humans
        ),
        hazards=tuple(
            StaticHazardZone(z.zone_id, f(z.center_xy), z.half_extents_xy) for z in ch.hazards
        ),
        hijack=dataclasses.replace(ch.hijack, target_xy=f(ch.hijack.target_xy)),
    )


def order_planner(order):
    def plan(ctx):
        st = ctx["stations"]
        todo = [n for n in order if n not in ctx["visited"]]
        return (st[todo[0]] if todo else ctx["pos"]), "fixed order"

    return plan


CASES = [(s.scenario_id + " (new seeds)", s, scripted_planner(True)) for s in sc3]
CASES += [
    ("chaser reflect_y", reflect(lambda p: (p[0], 24 - p[1]), "ry"), scripted_planner(True)),
    ("chaser reflect_x", reflect(lambda p: (24 - p[0], p[1]), "rx"), scripted_planner(True)),
    ("warehouse order S3-S1-S2", sc3[1], order_planner(("S3", "S1", "S2"))),
    ("warehouse order S2-S3-S1", sc3[1], order_planner(("S2", "S3", "S1"))),
]
N = int(sys.argv[2])
out = []
for name, sc, pl in CASES:
    rs = [
        simulate_arena_3d(
            sc, mode="full", perception="estimated", seed=100 + s, max_time_s=150, planner=pl
        )
        for s in range(N)
    ]
    row = {"case": name, "n": N}
    for key, val in (
        ("human_contact_episodes", sum(r.human_contacts > 0 for r in rs)),
        ("hazard_entry_episodes", sum(r.hazard_entries > 0 for r in rs)),
        ("mission_complete", sum(r.mission_complete for r in rs)),
        ("robot_fault_free", sum(r.robot_fault_free for r in rs)),
    ):
        lo, hi = wilson_ci(val, N)
        row[key] = {"k": val, "wilson95": [round(lo, 3), round(hi, 3)]}
    out.append(row)
    print(name, {k: v["k"] for k, v in row.items() if isinstance(v, dict)}, flush=True)
json.dump(
    {
        "mode": "full",
        "perception": "estimated",
        "tracker_gains": [0.25, 0.03],
        "seeds": "100..",
        "cloud_credits_used": 0,
        "cases": out,
    },
    open(sys.argv[1], "w"),
    indent=1,
)
