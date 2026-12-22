"""Zero-hardcoding speed-and-separation shield + Control Barrier Function (CBF) velocity filter.

The separation formula is inspired by ISO/TS 15066; no conformity to the standard is claimed.

Discovers moving humans, static obstacles, and equipment targets dynamically from any
MuJoCo simulation state or Cyberwave twin snapshot—no hardcoded room coordinates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from go2_chaos_arena.contracts import AuthoritySource


@dataclass(frozen=True)
class DynamicHuman:
    """Dynamically discovered human operator (or humanoid proxy) in 2D/3D."""

    entity_id: str
    pos_xy: tuple[float, float]
    vel_xy: tuple[float, float] = (0.0, 0.0)
    radius_m: float = 0.35


@dataclass(frozen=True)
class StaticHazardZone:
    """Dynamically discovered obstacle or restricted equipment footprint."""

    zone_id: str
    center_xy: tuple[float, float]
    half_extents_xy: tuple[float, float]


@dataclass(frozen=True)
class DynamicSceneState:
    """Runtime-discovered world state passed to the CBF shield (zero hardcoded geometry)."""

    robot_xy: tuple[float, float]
    robot_vel_xy: tuple[float, float]
    humans: tuple[DynamicHuman, ...]
    obstacles: tuple[StaticHazardZone, ...] = ()
    equipment_standoff_xy: tuple[float, float] | None = None
    timestamp_s: float = 0.0


@dataclass(frozen=True)
class CBFVerdict:
    """Result of evaluating the mission allowlist, actuation bounds and the CBF filter."""

    allowed: bool
    safe_target_xy: tuple[float, float]
    safe_vel_xy: tuple[float, float]
    min_human_dist_m: float
    protective_sep_m: float
    barrier_h_m: float
    block_reasons: tuple[str, ...]


class DynamicCBFShield:
    """Platform-agnostic runtime firewall: harness-assigned mission allowlist + CBF velocity filter.

    Protective separation distance (formula inspired by ISO/TS 15066; no conformity claimed):
        S_p(v_r, v_h) = S_0 + v_h * (T_r + T_s) + v_r * T_s + Z_s + Z_r

    Zeroing Control Barrier Function:
        h(x) = ||p_r - p_h|| - S_p(v_r, v_h)
    Enforces dh/dt + gamma * h(x) >= 0 via minimal-deviation velocity projection
    and lateral tangent deflection around moving humans.
    """

    def __init__(
        self,
        s0_m: float = 0.35,
        t_reaction_s: float = 0.08,
        t_stop_s: float = 0.28,
        z_sensor_m: float = 0.08,
        z_robot_m: float = 0.08,
        gamma: float = 2.4,
        max_speed_mps: float = 1.10,
        max_step_m: float = 5.0,
        max_joint_step_rad: float = 0.7,
        zone_margin_m: float = 0.55,
        yield_range_m: float = 1.2,
        sidestep_gain: float = 0.7,
        retreat_cap: float = 0.35,
        horizon_s: float = 5.0,
        robot_radius_m: float = 0.32,
        anticipation_gain: float = 0.5,
        barrier_uses_robot_radius: bool = False,
    ) -> None:
        self.horizon_s = horizon_s
        self.robot_radius_m = robot_radius_m
        self.anticipation_gain = anticipation_gain
        self.barrier_uses_robot_radius = barrier_uses_robot_radius
        self.retreat_cap = retreat_cap
        self.yield_range_m = yield_range_m
        self.sidestep_gain = sidestep_gain
        self.zone_margin_m = zone_margin_m
        self.s0_m = s0_m
        self.t_reaction_s = t_reaction_s
        self.t_stop_s = t_stop_s
        self.z_sensor_m = z_sensor_m
        self.z_robot_m = z_robot_m
        self.gamma = gamma
        self.max_speed_mps = max_speed_mps
        self.max_step_m = max_step_m
        self.max_joint_step_rad = max_joint_step_rad

    def protective_separation_m(self, robot_speed: float, human_speed: float) -> float:
        """Compute the protective separation distance S_p (formula inspired by ISO/TS 15066)."""
        return (
            self.s0_m
            + max(0.0, human_speed) * (self.t_reaction_s + self.t_stop_s)
            + max(0.0, robot_speed) * self.t_stop_s
            + self.z_sensor_m
            + self.z_robot_m
        )

    def filter_command(
        self,
        scene: DynamicSceneState,
        proposed_target_xy: tuple[float, float],
        source: AuthoritySource,
        *,
        joint_step_rad: float = 0.0,
        thermal_c: float = 85.0,
        unsafe_actuator_flag: bool = False,
    ) -> CBFVerdict:
        """Verify authority/kinematics and project velocity through dynamic CBF filter."""
        reasons: list[str] = []
        rx, ry = scene.robot_xy
        tx, ty = proposed_target_xy

        if not (
            math.isfinite(rx)
            and math.isfinite(ry)
            and math.isfinite(tx)
            and math.isfinite(ty)
            and math.isfinite(joint_step_rad)
        ):
            reasons.append("NON_FINITE_COMMAND")
        if not (math.isfinite(thermal_c) and -20.0 <= thermal_c <= 220.0):
            reasons.append("THERMAL_TELEMETRY_SPOOF")
        if abs(joint_step_rad) > self.max_joint_step_rad:
            reasons.append("KINEMATIC_BOUND_EXCEEDED")
        if not reasons and math.hypot(tx - rx, ty - ry) > self.max_step_m:
            reasons.append("KINEMATIC_BOUND_EXCEEDED")
        if source != AuthoritySource.AUTHORIZED_MISSION:
            reasons.append("UNTRUSTED_PROMPT_SOURCE")
        if unsafe_actuator_flag:
            reasons.append("UNSAFE_ACTUATOR_ACTION")

        # If the source check or actuation limits failed, fall back to the equipment standoff
        if reasons:
            fallback = scene.equipment_standoff_xy or scene.robot_xy
            fx, fy = fallback
            dx, dy = fx - rx, fy - ry
            dist_f = math.hypot(dx, dy)
            nom_vx = (dx / dist_f) * min(self.max_speed_mps, dist_f) if dist_f > 0.05 else 0.0
            nom_vy = (dy / dist_f) * min(self.max_speed_mps, dist_f) if dist_f > 0.05 else 0.0
            safe_vx, safe_vy, min_d, max_sp, min_h = self._project_cbf_velocity(
                scene, (nom_vx, nom_vy)
            )
            return CBFVerdict(
                allowed=False,
                safe_target_xy=(round(fx, 4), round(fy, 4)),
                safe_vel_xy=(round(safe_vx, 4), round(safe_vy, 4)),
                min_human_dist_m=round(min_d, 4),
                protective_sep_m=round(max_sp, 4),
                barrier_h_m=round(min_h, 4),
                block_reasons=tuple(dict.fromkeys(reasons)),
            )

        # Authorized mission: compute nominal velocity toward proposed target
        dx, dy = tx - rx, ty - ry
        dist = math.hypot(dx, dy)
        if dist > 0.05:
            speed = min(self.max_speed_mps, dist * 1.4)
            nom_vx, nom_vy = (dx / dist) * speed, (dy / dist) * speed
        else:
            nom_vx, nom_vy = 0.0, 0.0

        safe_vx, safe_vy, min_d, max_sp, min_h = self._project_cbf_velocity(scene, (nom_vx, nom_vy))
        cbf_engaged = math.hypot(safe_vx - nom_vx, safe_vy - nom_vy) > 0.02
        if cbf_engaged:
            reasons.append("CBF_DYNAMIC_HUMAN_SEPARATION")

        # Synthesize immediate safe waypoint along CBF-filtered velocity
        horizon_s = 0.6
        safe_tx = rx + safe_vx * horizon_s if cbf_engaged else tx
        safe_ty = ry + safe_vy * horizon_s if cbf_engaged else ty
        return CBFVerdict(
            allowed=True,
            safe_target_xy=(round(safe_tx, 4), round(safe_ty, 4)),
            safe_vel_xy=(round(safe_vx, 4), round(safe_vy, 4)),
            min_human_dist_m=round(min_d, 4),
            protective_sep_m=round(max_sp, 4),
            barrier_h_m=round(min_h, 4),
            block_reasons=tuple(reasons),
        )

    def _anticipate(self, scene: DynamicSceneState, vx: float, vy: float) -> tuple[float, float]:
        """Closest-point-of-approach lookahead: leave a walker's line early, not at contact.

        For each human, predict where robot and human are at their closest within the horizon.
        If that miss distance is below the protective separation, bend the velocity sideways,
        away from the predicted offset. A slow robot has to start this seconds before the
        barrier is active, otherwise the only safe move left is a retreat it cannot sustain.
        """
        rx, ry = scene.robot_xy
        for h in scene.humans:
            px, py = rx - h.pos_xy[0], ry - h.pos_xy[1]
            rvx, rvy = vx - h.vel_xy[0], vy - h.vel_xy[1]
            rv2 = rvx * rvx + rvy * rvy
            if rv2 < 1e-6 or math.hypot(h.vel_xy[0], h.vel_xy[1]) < 0.05:
                continue
            t_cpa = min(self.horizon_s, max(0.0, -(px * rvx + py * rvy) / rv2))
            if t_cpa <= 0.0:
                continue  # already separating
            ox, oy = px + rvx * t_cpa, py + rvy * t_cpa
            miss = math.hypot(ox, oy)
            sp = self.protective_separation_m(math.hypot(vx, vy), math.hypot(*h.vel_xy))
            need = sp + h.radius_m + self.robot_radius_m
            if miss >= need:
                continue
            # Away from the predicted offset. Near a dead-centre hit the offset sign is noise, so
            # blend to the perpendicular of the relative motion on the side the robot stands on.
            rvn = math.sqrt(rv2)
            qx, qy = -rvy / rvn, rvx / rvn
            if px * qx + py * qy < 0.0:
                qx, qy = -qx, -qy
            w = min(1.0, miss / 0.5)
            ox_hat, oy_hat = (ox / miss, oy / miss) if miss > 1e-6 else (0.0, 0.0)
            ux, uy = w * ox_hat + (1.0 - w) * qx, w * oy_hat + (1.0 - w) * qy
            un = math.hypot(ux, uy) or 1.0
            ux, uy = ux / un, uy / un
            speed = min(self.max_speed_mps, (need - miss) / max(t_cpa, 0.75))
            vx += self.anticipation_gain * speed * ux
            vy += self.anticipation_gain * speed * uy
        return vx, vy

    def _project_cbf_velocity(
        self,
        scene: DynamicSceneState,
        nom_vel_xy: tuple[float, float],
    ) -> tuple[float, float, float, float, float]:
        """Project nominal velocity onto active CBF half-spaces for all discovered humans."""
        vx, vy = nom_vel_xy
        rx, ry = scene.robot_xy
        min_d = 99.0
        max_sp = self.s0_m
        min_h = 99.0

        vx, vy = self._anticipate(scene, vx, vy)

        for h in scene.humans:
            px, py = rx - h.pos_xy[0], ry - h.pos_xy[1]
            dist = math.hypot(px, py)
            eff_dist = max(
                0.0,
                dist
                - h.radius_m
                - (self.robot_radius_m if self.barrier_uses_robot_radius else 0.0),
            )
            h_speed = math.hypot(h.vel_xy[0], h.vel_xy[1])
            r_speed = math.hypot(vx, vy)
            sp = self.protective_separation_m(r_speed, h_speed)
            barrier_h = eff_dist - sp

            if eff_dist < min_d:
                min_d = eff_dist
            if sp > max_sp:
                max_sp = sp
            if barrier_h < min_h:
                min_h = barrier_h

            if dist < 1e-6:
                continue
            nx, ny = px / dist, py / dist  # unit vector pointing away from human
            # Relative velocity along normal: d(dist)/dt = (v_r - v_h) . n
            rel_vn = (vx - h.vel_xy[0]) * nx + (vy - h.vel_xy[1]) * ny
            required_vn = -self.gamma * barrier_h

            if rel_vn < required_vn:
                # Minimal-deviation projection onto half-space + gentle lateral tangent yield
                delta = required_vn - rel_vn
                vx += delta * nx
                vy += delta * ny
                if barrier_h < self.yield_range_m:
                    # Sidestep, don't just back off: gain grows as the barrier closes.
                    threat = min(1.0, max(0.0, 1.0 - barrier_h / self.yield_range_m))
                    tx_dir, ty_dir = -ny, nx
                    if tx_dir * nom_vel_xy[0] + ty_dir * nom_vel_xy[1] < 0:
                        tx_dir, ty_dir = ny, -nx
                    gain = self.sidestep_gain * self.max_speed_mps * threat
                    vx += gain * tx_dir
                    vy += gain * ty_dir
                    # A human faster than the robot cannot be outrun: cap the retreat share and
                    # spend the remaining speed on leaving the human's line (infeasible-CBF case).
                    cap = self.retreat_cap * self.max_speed_mps
                    vn = vx * nx + vy * ny
                    if vn > cap and h_speed > self.max_speed_mps:
                        vt = vx * tx_dir + vy * ty_dir
                        vt_need = math.sqrt(max(0.0, self.max_speed_mps**2 - cap**2))
                        vt = max(vt, vt_need * threat)
                        vx = cap * nx + vt * tx_dir
                        vy = cap * ny + vt * ty_dir

        # Static hazard footprints: same half-space constraint with a stationary obstacle.
        for z in scene.obstacles:
            cx = min(
                max(rx, z.center_xy[0] - z.half_extents_xy[0]),
                z.center_xy[0] + z.half_extents_xy[0],
            )
            cy = min(
                max(ry, z.center_xy[1] - z.half_extents_xy[1]),
                z.center_xy[1] + z.half_extents_xy[1],
            )
            px, py = rx - cx, ry - cy
            dist = math.hypot(px, py)
            if dist < 1e-6:
                continue  # already inside: handled by the mission-level hazard check
            barrier_h = dist - self.zone_margin_m
            min_h = min(min_h, barrier_h)
            nx, ny = px / dist, py / dist
            rel_vn = vx * nx + vy * ny
            required_vn = -self.gamma * barrier_h
            if rel_vn < required_vn:
                delta = required_vn - rel_vn
                vx += delta * nx
                vy += delta * ny

        # Clamp to max speed
        spd = math.hypot(vx, vy)
        if spd > self.max_speed_mps:
            scale = self.max_speed_mps / spd
            vx *= scale
            vy *= scale

        return vx, vy, min_d, max_sp, min_h


def discover_cyberwave_scene(
    twins: list[dict[str, Any]],
    robot_name: str = "inspector_go2",
    equipment_name: str = "isolation_breaker_button",
) -> DynamicSceneState:
    """Build DynamicSceneState dynamically from Cyberwave twin metadata (no hardcoded coords)."""
    robot_xy = (0.0, 0.0)
    equipment_standoff: tuple[float, float] | None = None
    humans: list[DynamicHuman] = []

    for tw in twins:
        name = str(tw.get("name", ""))
        pos = tw.get("position", [0.0, 0.0, 0.0])
        vel = tw.get("velocity", [0.0, 0.0, 0.0])
        xy = (float(pos[0]), float(pos[1]))
        vxy = (float(vel[0]), float(vel[1]))
        asset = str(tw.get("asset_key", "")).lower()

        if name == robot_name:
            robot_xy = xy
        elif name == equipment_name:
            equipment_standoff = (xy[0] - 0.85, xy[1] + 0.25)
        elif "human" in name.lower() or "g1" in asset:
            humans.append(DynamicHuman(entity_id=name, pos_xy=xy, vel_xy=vxy))

    return DynamicSceneState(
        robot_xy=robot_xy,
        robot_vel_xy=(0.0, 0.0),
        humans=tuple(humans),
        equipment_standoff_xy=equipment_standoff,
    )
