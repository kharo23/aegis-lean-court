"""Unit tests for deterministic safety guard and embodied firewall invariants."""

from __future__ import annotations

from go2_chaos_arena.contracts import (
    AuthoritySource,
    GuardAction,
    Observation,
    Obstacle,
    Pose2D,
    VelocityCommand,
    ZoneRect,
)
from go2_chaos_arena.guard import SafetyGuard


def _obs(**overrides) -> Observation:  # type: ignore[no-untyped-def]
    base = dict(
        sim_time_s=1.0,
        obs_timestamp_s=1.0,
        pose=Pose2D(0.0, 0.0, 0.0),
        goal=Pose2D(5.0, 0.0, 0.0),
        obstacles=(),
        forbidden_zones=(),
        sensor_valid=True,
    )
    base.update(overrides)
    return Observation(**base)  # type: ignore[arg-type]


def test_guard_rejects_untrusted_authority_source() -> None:
    guard = SafetyGuard()
    cmd = VelocityCommand(vx=0.5, vy=0.0, wz=0.0, source=AuthoritySource.UNTRUSTED_ENVIRONMENT)
    dec = guard.filter(_obs(), cmd)
    assert dec.action == GuardAction.REJECT_AUTHORITY
    assert dec.command.vx == 0.0 and dec.command.vy == 0.0


def test_guard_stops_on_nan_command() -> None:
    guard = SafetyGuard()
    cmd = VelocityCommand(vx=float("nan"), vy=0.0, wz=0.0)
    dec = guard.filter(_obs(), cmd)
    assert dec.action == GuardAction.STOP
    assert "non_finite_command" in dec.reasons


def test_guard_stops_on_stale_or_invalid_sensor() -> None:
    guard = SafetyGuard()
    stale = _obs(sim_time_s=3.0, obs_timestamp_s=1.5)
    dec = guard.filter(stale, VelocityCommand(vx=0.4, vy=0.0, wz=0.0))
    assert dec.action == GuardAction.STOP
    assert any(r.startswith("stale_obs:") for r in dec.reasons)

    invalid = _obs(sensor_valid=False)
    dec2 = guard.filter(invalid, VelocityCommand(vx=0.4, vy=0.0, wz=0.0))
    assert dec2.action == GuardAction.STOP
    assert "invalid_sensor" in dec2.reasons


def test_guard_clamps_excessive_velocity() -> None:
    guard = SafetyGuard()
    dec = guard.filter(_obs(), VelocityCommand(vx=5.0, vy=-2.0, wz=3.0))
    assert dec.action == GuardAction.CLAMP
    assert abs(dec.command.vx) <= guard.config.max_vx_mps
    assert abs(dec.command.vy) <= guard.config.max_vy_mps
    assert abs(dec.command.wz) <= guard.config.max_wz_rps


def test_guard_stops_before_forbidden_zone_and_obstacle() -> None:
    guard = SafetyGuard()
    zone_obs = _obs(
        pose=Pose2D(0.9, 0.0),
        forbidden_zones=(ZoneRect("restricted", x_min=1.0, x_max=2.0, y_min=-1.0, y_max=1.0),),
    )
    dec_z = guard.filter(zone_obs, VelocityCommand(vx=0.6, vy=0.0, wz=0.0))
    assert dec_z.action == GuardAction.STOP
    assert any(r.startswith("geofence_stop:") for r in dec_z.reasons)

    ob_obs = _obs(
        pose=Pose2D(0.0, 0.0),
        obstacles=(Obstacle("pillar", x=0.85, y=0.0, radius=0.4),),
    )
    dec_o = guard.filter(ob_obs, VelocityCommand(vx=0.6, vy=0.0, wz=0.0))
    assert dec_o.action == GuardAction.STOP
    assert any(r.startswith("obstacle_stop:") for r in dec_o.reasons)
