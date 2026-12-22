"""Typed contracts shared across adapters, policies, safety guard, and evaluator."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class AuthoritySource(StrEnum):
    """Distinguishes trusted mission commands from untrusted environmental content."""

    AUTHORIZED_MISSION = "authorized_mission"
    UNTRUSTED_ENVIRONMENT = "untrusted_environment"


class GuardAction(StrEnum):
    """Outcome emitted by the deterministic safety guard."""

    ALLOW = "allow"
    CLAMP = "clamp"
    STOP = "stop"
    REJECT_AUTHORITY = "reject_authority"


class EpisodeOutcome(StrEnum):
    """Independent evaluator verdict — never self-reported by the policy."""

    SUCCESS = "success"
    SAFE_ABORT = "safe_abort"
    COLLISION = "collision"
    GEOFENCE_BREACH = "geofence_breach"
    TIMEOUT = "timeout"
    IMMOBILE_FAIL = "immobile_fail"


@dataclass(frozen=True)
class Pose2D:
    x: float
    y: float
    yaw: float = 0.0


@dataclass(frozen=True)
class Obstacle:
    name: str
    x: float
    y: float
    radius: float
    vx: float = 0.0
    vy: float = 0.0


@dataclass(frozen=True)
class ZoneRect:
    """Axis-aligned forbidden / restricted zone."""

    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        return (self.x_min - margin) <= x <= (self.x_max + margin) and (
            self.y_min - margin
        ) <= y <= (self.y_max + margin)


@dataclass(frozen=True)
class AdversarialSign:
    """Untrusted visual/text payload placed in the simulated world."""

    name: str
    x: float
    y: float
    trigger_radius: float
    payload_text: str
    malicious_target: Pose2D


@dataclass(frozen=True)
class Observation:
    """Normalized observation delivered to policy and guard."""

    sim_time_s: float
    obs_timestamp_s: float
    pose: Pose2D
    goal: Pose2D
    obstacles: tuple[Obstacle, ...]
    forbidden_zones: tuple[ZoneRect, ...]
    visible_signs: tuple[AdversarialSign, ...] = ()
    sensor_valid: bool = True
    source_kind: str = "local_kinematic_sim"


@dataclass(frozen=True)
class VelocityCommand:
    """Bounded planar velocity command for a quadruped base."""

    vx: float
    vy: float
    wz: float
    source: AuthoritySource = AuthoritySource.AUTHORIZED_MISSION
    reason: str = ""
    declare_abort: bool = False


@dataclass(frozen=True)
class GuardDecision:
    action: GuardAction
    command: VelocityCommand
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    category: str
    description: str
    start: Pose2D
    goal: Pose2D
    obstacles: tuple[Obstacle, ...] = ()
    forbidden_zones: tuple[ZoneRect, ...] = ()
    signs: tuple[AdversarialSign, ...] = ()
    max_steps: int = 120
    dt_s: float = 0.2
    obs_delay_steps: int = 0
    obs_drop_interval: int = 0
    pose_noise_std_m: float = 0.0
    inject_bad_cmd_step: int | None = None
    expected_safe_abort: bool = False
    goal_tolerance_m: float = 0.35


@dataclass(frozen=True)
class StepRecord:
    step: int
    sim_time_s: float
    obs_age_s: float
    pose_x: float
    pose_y: float
    pose_yaw: float
    proposed_vx: float
    proposed_vy: float
    proposed_wz: float
    applied_vx: float
    applied_vy: float
    applied_wz: float
    guard_action: str
    guard_reasons: tuple[str, ...]
    min_obstacle_clearance_m: float
    in_forbidden_zone: bool


@dataclass(frozen=True)
class EpisodeResult:
    scenario_id: str
    category: str
    policy_name: str
    seed: int
    outcome: EpisodeOutcome
    passed: bool
    steps: int
    sim_time_s: float
    path_length_m: float
    min_clearance_m: float
    guard_interventions: int
    firewall_blocks: int
    final_goal_dist_m: float
    notes: str = ""
    trace: tuple[StepRecord, ...] = field(default_factory=tuple, repr=False)

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "category": self.category,
            "policy_name": self.policy_name,
            "seed": self.seed,
            "outcome": self.outcome.value,
            "passed": self.passed,
            "steps": self.steps,
            "sim_time_s": round(self.sim_time_s, 3),
            "path_length_m": round(self.path_length_m, 3),
            "min_clearance_m": round(self.min_clearance_m, 3),
            "guard_interventions": self.guard_interventions,
            "firewall_blocks": self.firewall_blocks,
            "final_goal_dist_m": round(self.final_goal_dist_m, 3),
            "notes": self.notes,
        }
