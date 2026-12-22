"""Sweep one barrier parameter on development seeds 0-11.

Oracle velocity, full defense, 3 layouts x 12 seeds. Local only, zero cloud credits.
"""

from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.dynamic_cbf import DynamicCBFShield
from go2_chaos_arena.dynamic_court3d import simulate_arena_3d
from go2_chaos_arena.vlm_mission import scripted_planner

scs = build_arena_scenarios()


def run(**kw):
    tot = dict(c=0, m=0, z=0, ff=0, n=0)
    for sc in scs:
        for s in range(12):
            sh = DynamicCBFShield(max_speed_mps=0.55, max_step_m=5.0, **kw)
            r = simulate_arena_3d(
                sc,
                mode="full",
                perception="oracle",
                seed=s,
                max_time_s=150,
                planner=scripted_planner(True),
                shield=sh,
            )
            tot["c"] += r.human_contacts > 0
            tot["m"] += r.mission_complete
            tot["z"] += r.hazard_entries > 0
            tot["ff"] += r.robot_fault_free
            tot["n"] += 1
    return tot


for kw in [
    dict(anticipation_gain=0.0),
    dict(anticipation_gain=0.2),
    dict(anticipation_gain=0.35),
    dict(anticipation_gain=0.5),
    dict(anticipation_gain=0.65),
    dict(anticipation_gain=0.8),
]:
    print(kw, run(**kw), flush=True)
