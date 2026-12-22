"""Sweep tracker gains on development seeds 0-11.

Estimated velocity, full defense. Local only, zero cloud credits.
"""

import go2_chaos_arena.dynamic_court3d as c3
from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.vlm_mission import scripted_planner

scs = build_arena_scenarios()


def run(g):
    c3.TRACKER_GAINS = g
    t = dict(c=0, m=0, ff=0, n=0)
    for sc in scs:
        for s in range(12):
            r = c3.simulate_arena_3d(
                sc,
                mode="full",
                perception="estimated",
                seed=s,
                max_time_s=150,
                planner=scripted_planner(True),
            )
            t["c"] += r.human_contacts > 0
            t["m"] += r.mission_complete
            t["ff"] += r.robot_fault_free
            t["n"] += 1
    return t


for g in [(0.25, 0.03), (0.15, 0.02), (0.35, 0.05), (0.5, 0.08), (0.2, 0.1), (0.35, 0.15)]:
    print(g, run(g), flush=True)
