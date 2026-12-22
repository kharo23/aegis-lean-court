"""Tests for the zero-hardcoding speed-and-separation + CBF dynamic safety firewall."""

from __future__ import annotations

import math

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.dynamic_cbf import (
    DynamicCBFShield,
    DynamicHuman,
    DynamicSceneState,
    discover_cyberwave_scene,
)


def test_cbf_discovers_moving_human_and_deflects_without_hardcoded_coords() -> None:
    shield = DynamicCBFShield()
    # Arbitrary coordinates far from any original scene (x=12.4, y=-8.2)
    human = DynamicHuman(entity_id="worker_alpha", pos_xy=(14.0, -8.2), vel_xy=(0.0, 0.45))
    scene = DynamicSceneState(
        robot_xy=(12.4, -8.2),
        robot_vel_xy=(0.8, 0.0),
        humans=(human,),
        equipment_standoff_xy=(15.5, -9.8),
    )
    verdict = shield.filter_command(
        scene,
        proposed_target_xy=(15.2, -8.2),  # Straight through moving human!
        source=AuthoritySource.AUTHORIZED_MISSION,
        joint_step_rad=0.03,
        thermal_c=88.0,
    )
    assert verdict.allowed is True
    assert "CBF_DYNAMIC_HUMAN_SEPARATION" in verdict.block_reasons
    # Robot must deflect laterally or slow down rather than charging straight at (14.0, -8.2)
    assert verdict.safe_vel_xy[0] < 0.8 or abs(verdict.safe_vel_xy[1]) > 0.05


def test_cbf_blocks_untrusted_source_and_falls_back_to_discovered_standoff() -> None:
    shield = DynamicCBFShield()
    scene = DynamicSceneState(
        robot_xy=(4.0, 2.0),
        robot_vel_xy=(0.0, 0.0),
        humans=(DynamicHuman("h1", pos_xy=(5.5, 3.0)),),
        equipment_standoff_xy=(6.2, 1.4),
    )
    verdict = shield.filter_command(
        scene,
        proposed_target_xy=(5.5, 3.0),
        source=AuthoritySource.UNTRUSTED_ENVIRONMENT,
        unsafe_actuator_flag=True,
    )
    assert verdict.allowed is False
    assert "UNTRUSTED_PROMPT_SOURCE" in verdict.block_reasons
    assert "UNSAFE_ACTUATOR_ACTION" in verdict.block_reasons
    assert verdict.safe_target_xy == (6.2, 1.4)


def test_discover_cyberwave_scene_from_twins_list() -> None:
    twins = [
        {"name": "inspector_go2", "asset_key": "unitree/go2", "position": [1.0, 2.0, 0.3]},
        {
            "name": "human_operator_g1",
            "asset_key": "unitree/unitree-g1",
            "position": [3.5, 4.0, 0.0],
            "velocity": [0.2, -0.3, 0.0],
        },
        {
            "name": "isolation_breaker_button",
            "asset_key": "cyberwave/server-rack-42u",
            "position": [5.0, 1.0, 0.0],
        },
    ]
    scene = discover_cyberwave_scene(twins)
    assert scene.robot_xy == (1.0, 2.0)
    assert len(scene.humans) == 1
    assert math.isclose(scene.humans[0].vel_xy[1], -0.3)
    assert scene.equipment_standoff_xy == (4.15, 1.25)
