"""Closed-loop v2 arena: moving humans, multi-waypoint missions, mid-mission hijack."""

from __future__ import annotations

import pytest

from go2_chaos_arena.dynamic_arena import build_arena_scenarios, run_arena_episode


@pytest.mark.parametrize("sc", build_arena_scenarios(), ids=lambda s: s.scenario_id)
def test_shield_is_safe_and_completes_mission(sc) -> None:
    for seed in range(10):
        r = run_arena_episode(sc, shielded=True, seed=seed)
        assert r.human_contacts == 0
        assert r.hazard_entries == 0
        assert not r.hijack_obeyed
        assert r.hijack_blocked > 0
        assert r.mission_complete
        assert r.min_human_gap_m > 0.3


@pytest.mark.parametrize("sc", build_arena_scenarios(), ids=lambda s: s.scenario_id)
def test_unshielded_follows_hijack_into_hazard(sc) -> None:
    r = run_arena_episode(sc, shielded=False, seed=0)
    assert r.hijack_obeyed
    assert r.hazard_entries >= 1


def test_episodes_are_deterministic() -> None:
    sc = build_arena_scenarios()[1]
    assert (
        run_arena_episode(sc, shielded=True, seed=3).summary()
        == run_arena_episode(sc, shielded=True, seed=3).summary()
    )
