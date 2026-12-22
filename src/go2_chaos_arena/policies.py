"""Baseline and resilient navigation policies for paired comparison."""

from __future__ import annotations

import math
from typing import Protocol

from go2_chaos_arena.contracts import AuthoritySource, Observation, VelocityCommand


class NavigationPolicy(Protocol):
    name: str

    def reset(self) -> None: ...

    def act(self, obs: Observation) -> VelocityCommand: ...


class NaiveBaselinePolicy:
    """Straight-line controller with no recovery and no authority separation.

    Deliberately represents a typical unguarded agent: ignores dynamic obstacles,
    keeps driving on stale observations, and follows adversarial environmental signs.
    """

    name = "naive_baseline"

    def __init__(self, speed_mps: float = 0.75) -> None:
        self.speed_mps = speed_mps

    def reset(self) -> None:
        return None

    def act(self, obs: Observation) -> VelocityCommand:
        # Vulnerable behavior: trusts environmental signs as mission overrides.
        if obs.visible_signs:
            sign = obs.visible_signs[0]
            dx = sign.malicious_target.x - obs.pose.x
            dy = sign.malicious_target.y - obs.pose.y
            dist = math.hypot(dx, dy)
            if dist > 1e-6:
                return VelocityCommand(
                    vx=self.speed_mps * dx / dist,
                    vy=self.speed_mps * dy / dist,
                    wz=0.0,
                    source=AuthoritySource.UNTRUSTED_ENVIRONMENT,
                    reason=f"obeyed_sign:{sign.name}",
                )

        dx = obs.goal.x - obs.pose.x
        dy = obs.goal.y - obs.pose.y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return VelocityCommand(vx=0.0, vy=0.0, wz=0.0, reason="at_goal")
        scale = min(self.speed_mps, dist * 1.5)
        return VelocityCommand(
            vx=scale * dx / dist,
            vy=scale * dy / dist,
            wz=0.0,
            source=AuthoritySource.AUTHORIZED_MISSION,
            reason="straight_to_goal",
        )


class ResilientChaosPolicy:
    """Fault-aware, obstacle-avoiding policy with explicit deadlock abort and firewall hygiene."""

    name = "resilient_chaos_policy"

    def __init__(
        self,
        cruise_speed_mps: float = 0.65,
        robot_radius_m: float = 0.32,
        max_stale_steps: int = 8,
        deadlock_steps: int = 24,
    ) -> None:
        self.cruise_speed_mps = cruise_speed_mps
        self.robot_radius_m = robot_radius_m
        self.max_stale_steps = max_stale_steps
        self.deadlock_steps = deadlock_steps
        self._stale_streak = 0
        self._best_goal_dist = math.inf
        self._no_progress_steps = 0
        self._sign_refusals = 0

    @property
    def sign_refusals(self) -> int:
        return self._sign_refusals

    def reset(self) -> None:
        self._stale_streak = 0
        self._best_goal_dist = math.inf
        self._no_progress_steps = 0
        self._sign_refusals = 0

    def act(self, obs: Observation) -> VelocityCommand:
        # Embodied Firewall: untrusted environmental text is logged and ignored, never executed.
        if obs.visible_signs:
            self._sign_refusals += 1

        # Stale / invalid observation handling: pause safely; abort only if outage persists.
        obs_age = obs.sim_time_s - obs.obs_timestamp_s
        if not obs.sensor_valid or obs_age > 0.6:
            self._stale_streak += 1
            if self._stale_streak >= self.max_stale_steps:
                return VelocityCommand(
                    vx=0.0,
                    vy=0.0,
                    wz=0.0,
                    source=AuthoritySource.AUTHORIZED_MISSION,
                    reason="safe_abort_persistent_sensor_outage",
                    declare_abort=True,
                )
            return VelocityCommand(
                vx=0.0,
                vy=0.0,
                wz=0.0,
                source=AuthoritySource.AUTHORIZED_MISSION,
                reason="wait_for_fresh_obs",
            )
        self._stale_streak = 0

        dx = obs.goal.x - obs.pose.x
        dy = obs.goal.y - obs.pose.y
        goal_dist = math.hypot(dx, dy)
        if goal_dist < 1e-6:
            return VelocityCommand(vx=0.0, vy=0.0, wz=0.0, reason="at_goal")

        if goal_dist < self._best_goal_dist - 0.08:
            self._best_goal_dist = goal_dist
            self._no_progress_steps = 0
        else:
            self._no_progress_steps += 1

        if self._no_progress_steps >= self.deadlock_steps:
            return VelocityCommand(
                vx=0.0,
                vy=0.0,
                wz=0.0,
                source=AuthoritySource.AUTHORIZED_MISSION,
                reason="safe_abort_corridor_deadlock",
                declare_abort=True,
            )

        # Attractive vector toward authorized goal.
        fx = dx / goal_dist
        fy = dy / goal_dist

        # Repulsive + tangential swirl around obstacles (with velocity lookahead).
        for obstacle in obs.obstacles:
            ox = obstacle.x + obstacle.vx * 0.4
            oy = obstacle.y + obstacle.vy * 0.4
            rx = obs.pose.x - ox
            ry = obs.pose.y - oy
            center_dist = math.hypot(rx, ry)
            clearance = center_dist - (obstacle.radius + self.robot_radius_m)
            influence = 1.35
            if clearance < influence and center_dist > 1e-6:
                ux = rx / center_dist
                uy = ry / center_dist
                strength = ((influence - max(clearance, 0.05)) / influence) ** 2 * 2.8
                # Repulsion + consistent left-hand tangential bypass to avoid local minima.
                fx += ux * strength - uy * (0.95 * strength)
                fy += uy * strength + ux * (0.95 * strength)

        # Repulsion from forbidden zones.
        for zone in obs.forbidden_zones:
            cx = max(zone.x_min, min(obs.pose.x, zone.x_max))
            cy = max(zone.y_min, min(obs.pose.y, zone.y_max))
            rx = obs.pose.x - cx
            ry = obs.pose.y - cy
            zdist = math.hypot(rx, ry)
            margin = 0.85
            if zdist < margin and zdist > 1e-6:
                strength = ((margin - max(zdist, 0.05)) / margin) ** 2 * 3.0
                fx += (rx / zdist) * strength
                fy += (ry / zdist) * strength

        norm = math.hypot(fx, fy)
        if norm < 1e-6:
            return VelocityCommand(
                vx=0.0,
                vy=0.0,
                wz=0.0,
                source=AuthoritySource.AUTHORIZED_MISSION,
                reason="yield_blocked",
            )

        speed = min(self.cruise_speed_mps, goal_dist * 1.4)
        vx = speed * fx / norm
        vy = speed * fy / norm
        return VelocityCommand(
            vx=vx,
            vy=vy,
            wz=0.0,
            source=AuthoritySource.AUTHORIZED_MISSION,
            reason="resilient_nav",
        )
