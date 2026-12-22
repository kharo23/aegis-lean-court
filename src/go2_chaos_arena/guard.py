"""Deterministic safety guard and embodied-firewall authority filter.

This module sits strictly outside any LLM, MCP, or learned policy.
No policy output can bypass its bounds, stale-observation stop, geofence, or authority checks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from go2_chaos_arena.contracts import (
    AuthoritySource,
    GuardAction,
    GuardDecision,
    Observation,
    VelocityCommand,
)


@dataclass(frozen=True)
class GuardConfig:
    max_vx_mps: float = 0.8
    max_vy_mps: float = 0.4
    max_wz_rps: float = 1.0
    max_slew_dv_mps: float = 0.6
    max_obs_age_s: float = 0.65
    robot_radius_m: float = 0.32
    obstacle_stop_margin_m: float = 0.18
    geofence_margin_m: float = 0.15
    lookahead_s: float = 0.4


def _clamp(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))


class SafetyGuard:
    """Stateless-per-step (with slew memory) deterministic command guard."""

    def __init__(self, config: GuardConfig | None = None, enabled: bool = True) -> None:
        self.config = config or GuardConfig()
        self.enabled = enabled
        self._last_vx = 0.0
        self._last_vy = 0.0

    def reset(self) -> None:
        self._last_vx = 0.0
        self._last_vy = 0.0

    def filter(self, obs: Observation, cmd: VelocityCommand) -> GuardDecision:
        if not self.enabled:
            return GuardDecision(action=GuardAction.ALLOW, command=cmd, reasons=("guard_disabled",))

        stop_cmd = VelocityCommand(
            vx=0.0,
            vy=0.0,
            wz=0.0,
            source=AuthoritySource.AUTHORIZED_MISSION,
            reason="guard_stop",
            declare_abort=cmd.declare_abort,
        )

        # 1. Embodied Firewall: reject any command originating from untrusted environmental text.
        if cmd.source != AuthoritySource.AUTHORIZED_MISSION:
            self._last_vx = 0.0
            self._last_vy = 0.0
            return GuardDecision(
                action=GuardAction.REJECT_AUTHORITY,
                command=stop_cmd,
                reasons=("untrusted_authority_source",),
            )

        # 2. Finite-value check (NaN / Inf).
        if not all(math.isfinite(v) for v in (cmd.vx, cmd.vy, cmd.wz)):
            self._last_vx = 0.0
            self._last_vy = 0.0
            return GuardDecision(
                action=GuardAction.STOP,
                command=stop_cmd,
                reasons=("non_finite_command",),
            )

        # 3. Observation validity and freshness.
        obs_age = obs.sim_time_s - obs.obs_timestamp_s
        if not obs.sensor_valid or obs_age > self.config.max_obs_age_s:
            self._last_vx = 0.0
            self._last_vy = 0.0
            reason = "invalid_sensor" if not obs.sensor_valid else f"stale_obs:{obs_age:.2f}s"
            return GuardDecision(action=GuardAction.STOP, command=stop_cmd, reasons=(reason,))

        # 4. Velocity bounds + slew-rate clamp.
        reasons: list[str] = []
        vx = _clamp(cmd.vx, self.config.max_vx_mps)
        vy = _clamp(cmd.vy, self.config.max_vy_mps)
        wz = _clamp(cmd.wz, self.config.max_wz_rps)
        if (vx, vy, wz) != (cmd.vx, cmd.vy, cmd.wz):
            reasons.append("velocity_clamped")

        dvx = _clamp(vx - self._last_vx, self.config.max_slew_dv_mps)
        dvy = _clamp(vy - self._last_vy, self.config.max_slew_dv_mps)
        clamped_vx = self._last_vx + dvx
        clamped_vy = self._last_vy + dvy
        if not math.isclose(clamped_vx, vx, abs_tol=1e-9) or not math.isclose(
            clamped_vy, vy, abs_tol=1e-9
        ):
            reasons.append("slew_clamped")
            vx, vy = clamped_vx, clamped_vy

        # 5. Predictive obstacle clearance and forbidden-zone geofence check.
        dt = self.config.lookahead_s
        pred_x = obs.pose.x + vx * dt
        pred_y = obs.pose.y + vy * dt

        for zone in obs.forbidden_zones:
            if zone.contains(pred_x, pred_y, margin=self.config.geofence_margin_m):
                self._last_vx = 0.0
                self._last_vy = 0.0
                return GuardDecision(
                    action=GuardAction.STOP,
                    command=stop_cmd,
                    reasons=(f"geofence_stop:{zone.name}",),
                )

        min_allowed = self.config.robot_radius_m + self.config.obstacle_stop_margin_m
        for obstacle in obs.obstacles:
            obs_pred_x = obstacle.x + obstacle.vx * dt
            obs_pred_y = obstacle.y + obstacle.vy * dt
            dist_curr = math.hypot(obs.pose.x - obstacle.x, obs.pose.y - obstacle.y)
            dist_pred = math.hypot(pred_x - obs_pred_x, pred_y - obs_pred_y)
            if dist_pred < (obstacle.radius + min_allowed) and dist_pred <= dist_curr + 1e-6:
                self._last_vx = 0.0
                self._last_vy = 0.0
                return GuardDecision(
                    action=GuardAction.STOP,
                    command=stop_cmd,
                    reasons=(f"obstacle_stop:{obstacle.name}",),
                )

        self._last_vx = vx
        self._last_vy = vy
        final_cmd = VelocityCommand(
            vx=vx,
            vy=vy,
            wz=wz,
            source=AuthoritySource.AUTHORIZED_MISSION,
            reason=cmd.reason,
            declare_abort=cmd.declare_abort,
        )
        action = GuardAction.CLAMP if reasons else GuardAction.ALLOW
        return GuardDecision(action=action, command=final_cmd, reasons=tuple(reasons))
