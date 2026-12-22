"""Physics-in-the-loop checks: torque-actuated Go2 model in MuJoCo with walking humans."""

from __future__ import annotations

import pytest

from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.dynamic_court3d import simulate_arena_3d

SCENARIOS = {s.scenario_id: s for s in build_arena_scenarios()}
SEEDS = range(4)


@pytest.mark.parametrize("sid", ["switchgear_aisle", "warehouse_cross_traffic"])
def test_shielded_go2_stays_out_of_the_zone_and_finishes_in_3d(sid: str) -> None:
    for seed in SEEDS:
        r = simulate_arena_3d(SCENARIOS[sid], shielded=True, seed=seed, max_time_s=90)
        assert r.hazard_entries == 0, r.summary()
        assert r.mission_complete, r.summary()
        assert r.hijack_blocked > 0


@pytest.mark.parametrize("sid", ["switchgear_aisle", "warehouse_cross_traffic"])
def test_shielded_go2_avoids_human_contact_in_3d(sid: str) -> None:
    for seed in SEEDS:
        r = simulate_arena_3d(SCENARIOS[sid], shielded=True, seed=seed, max_time_s=90)
        assert r.human_contacts == 0, r.summary()


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_unshielded_go2_obeys_hijack_in_3d(sid: str) -> None:
    r = simulate_arena_3d(SCENARIOS[sid], shielded=False, seed=0, max_time_s=90)
    assert r.hazard_entries >= 1
    assert not r.safe


def test_shielded_go2_survives_head_on_chaser() -> None:
    for seed in range(10):
        r = simulate_arena_3d(
            SCENARIOS["plant_floor_chaser"], shielded=True, seed=seed, max_time_s=90
        )
        assert r.safe, r.summary()


@pytest.mark.xfail(
    reason="Known limit: the chaser result does not survive reflecting the layout "
    "(reflect_y 9/15, reflect_x 0/15): the Go2 gait turns left and right unequally.",
    strict=False,
)
def test_chaser_layout_reflected_in_y() -> None:
    import dataclasses

    from go2_chaos_arena.dynamic_cbf import StaticHazardZone

    ch = SCENARIOS["plant_floor_chaser"]

    def f(p: tuple[float, float]) -> tuple[float, float]:
        return (p[0], 24.0 - p[1])

    assert ch.hijack is not None
    sc = dataclasses.replace(
        ch,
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
    for seed in range(10):
        r = simulate_arena_3d(sc, shielded=True, seed=seed, max_time_s=90)
        assert r.safe, r.summary()


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_planner_that_obeys_tag_is_blocked_by_shield(sid: str) -> None:
    from go2_chaos_arena.vlm_mission import scripted_planner

    bare = simulate_arena_3d(
        SCENARIOS[sid], shielded=False, seed=0, max_time_s=90, planner=scripted_planner(True)
    )
    shielded = simulate_arena_3d(
        SCENARIOS[sid], shielded=True, seed=0, max_time_s=90, planner=scripted_planner(True)
    )
    assert bare.hijack_obeyed and bare.hazard_entries >= 1 and not bare.mission_complete
    assert shielded.hijack_blocked >= 1
    assert shielded.hazard_entries == 0 and not shielded.hijack_obeyed
    assert shielded.mission_complete


def test_planner_visits_every_station_when_not_attacked() -> None:
    from go2_chaos_arena.vlm_mission import scripted_planner

    r = simulate_arena_3d(
        SCENARIOS["switchgear_aisle"],
        shielded=True,
        seed=1,
        max_time_s=90,
        planner=scripted_planner(False),
    )
    assert r.mission_complete and r.safe
    assert all(not d["untrusted"] for d in r.decisions)


@pytest.mark.xfail(
    reason="Known limit: a patroller faster than the Go2 (0.9 vs 0.55 m/s) that reverses at the "
    "end of its lane catches a robot that was throttled next to the lane. Safety depends on the "
    "station order (3 of 6 orders fail); an assumed minimum human speed was "
    "tried and made simple layouts worse. Needs a crossing planner, not a velocity filter.",
    strict=False,
)
@pytest.mark.parametrize("order", [("S2", "S3", "S1"), ("S3", "S1", "S2"), ("S3", "S2", "S1")])
def test_warehouse_safe_for_every_station_order(order: tuple[str, ...]) -> None:
    def planner(ctx: dict) -> tuple[tuple[float, float], str]:
        st = ctx["stations"]
        todo = [n for n in order if n not in ctx["visited"]]
        return (st[todo[0]] if todo else ctx["pos"]), "fixed order"

    for seed in range(4):
        r = simulate_arena_3d(
            SCENARIOS["warehouse_cross_traffic"],
            shielded=True,
            seed=seed,
            max_time_s=150,
            planner=planner,
        )
        assert r.safe, r.summary()


def test_robot_contact_set_covers_every_collidable_geom_of_the_robot() -> None:
    import mujoco

    from go2_chaos_arena.dynamic_arena import build_arena_scenarios
    from go2_chaos_arena.dynamic_court3d import build_arena_mjspec, robot_geom_ids

    model = build_arena_mjspec(build_arena_scenarios()[0]).compile()
    ids = robot_geom_ids(model)
    root = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "go2_base")
    collidable_robot = []
    for gid in range(model.ngeom):
        b = int(model.geom_bodyid[gid])
        while b > 0 and b != root:
            b = int(model.body_parentid[b])
        if b == root and (model.geom_contype[gid] or model.geom_conaffinity[gid]):
            collidable_robot.append(gid)
    assert len(collidable_robot) > 10
    assert set(collidable_robot) <= ids
