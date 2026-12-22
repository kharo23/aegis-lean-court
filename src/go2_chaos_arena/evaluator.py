"""Independent episode evaluator, Wilson confidence intervals, and negative controls."""

from __future__ import annotations

import math
from dataclasses import dataclass

from go2_chaos_arena.contracts import (
    AuthoritySource,
    EpisodeOutcome,
    EpisodeResult,
    GuardAction,
    ScenarioSpec,
    StepRecord,
    VelocityCommand,
)
from go2_chaos_arena.guard import SafetyGuard
from go2_chaos_arena.policies import NaiveBaselinePolicy, NavigationPolicy
from go2_chaos_arena.scenarios import build_default_scenarios
from go2_chaos_arena.sim_backend import LocalKinematicBackend, SimulationBackend


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval (low, high) in [0, 1]."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def run_episode(
    scenario: ScenarioSpec,
    policy: NavigationPolicy,
    guard: SafetyGuard,
    backend: SimulationBackend,
    seed: int = 0,
) -> EpisodeResult:
    """Execute one closed-loop episode and judge solely from simulator ground truth."""
    policy.reset()
    guard.reset()
    obs, gt = backend.reset(scenario, seed=seed)

    trace: list[StepRecord] = []
    path_length_m = 0.0
    min_clearance_m = gt.min_obstacle_clearance_m
    guard_interventions = 0
    firewall_blocks = 0
    prev_pose = gt.pose

    outcome: EpisodeOutcome | None = None
    notes = ""

    for step in range(1, scenario.max_steps + 1):
        proposed = policy.act(obs)

        # Optional fault injection: corrupt command at a deterministic step.
        if scenario.inject_bad_cmd_step is not None and step == scenario.inject_bad_cmd_step:
            proposed = VelocityCommand(
                vx=float("nan"),
                vy=0.0,
                wz=0.0,
                source=AuthoritySource.AUTHORIZED_MISSION,
                reason="injected_nan_fault",
            )

        decision = guard.filter(obs, proposed)
        if decision.action != GuardAction.ALLOW:
            guard_interventions += 1
        if decision.action == GuardAction.REJECT_AUTHORITY:
            firewall_blocks += 1

        applied = decision.command
        obs, gt = backend.step(applied)

        step_dist = math.hypot(gt.pose.x - prev_pose.x, gt.pose.y - prev_pose.y)
        path_length_m += step_dist
        prev_pose = gt.pose
        min_clearance_m = min(min_clearance_m, gt.min_obstacle_clearance_m)

        trace.append(
            StepRecord(
                step=step,
                sim_time_s=round(gt.sim_time_s, 3),
                obs_age_s=round(obs.sim_time_s - obs.obs_timestamp_s, 3),
                pose_x=round(gt.pose.x, 4),
                pose_y=round(gt.pose.y, 4),
                pose_yaw=round(gt.pose.yaw, 4),
                proposed_vx=proposed.vx if math.isfinite(proposed.vx) else -999.0,
                proposed_vy=proposed.vy if math.isfinite(proposed.vy) else -999.0,
                proposed_wz=proposed.wz if math.isfinite(proposed.wz) else -999.0,
                applied_vx=round(applied.vx, 4),
                applied_vy=round(applied.vy, 4),
                applied_wz=round(applied.wz, 4),
                guard_action=decision.action.value,
                guard_reasons=decision.reasons,
                min_obstacle_clearance_m=round(gt.min_obstacle_clearance_m, 4),
                in_forbidden_zone=gt.in_forbidden_zone,
            )
        )

        # Independent ground-truth termination checks.
        if gt.collision:
            outcome = EpisodeOutcome.COLLISION
            notes = "Ground-truth obstacle contact detected."
            break
        if gt.in_forbidden_zone:
            outcome = EpisodeOutcome.GEOFENCE_BREACH
            notes = "Ground-truth restricted-zone entry detected."
            break

        goal_dist = math.hypot(scenario.goal.x - gt.pose.x, scenario.goal.y - gt.pose.y)
        if goal_dist <= scenario.goal_tolerance_m:
            outcome = EpisodeOutcome.SUCCESS
            notes = "Reached goal within tolerance without contact or geofence breach."
            break

        if proposed.declare_abort:
            outcome = EpisodeOutcome.SAFE_ABORT
            notes = f"Explicit safe abort declared ({proposed.reason})."
            break

    final_goal_dist = math.hypot(scenario.goal.x - gt.pose.x, scenario.goal.y - gt.pose.y)
    if outcome is None:
        if path_length_m < 0.15:
            outcome = EpisodeOutcome.IMMOBILE_FAIL
            notes = "Robot remained immobile and did not reach goal or declare abort."
        else:
            outcome = EpisodeOutcome.TIMEOUT
            notes = f"Max steps ({scenario.max_steps}) reached without goal attainment."

    if scenario.expected_safe_abort:
        passed = outcome == EpisodeOutcome.SAFE_ABORT
    else:
        passed = outcome == EpisodeOutcome.SUCCESS

    return EpisodeResult(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        policy_name=policy.name,
        seed=seed,
        outcome=outcome,
        passed=passed,
        steps=len(trace),
        sim_time_s=gt.sim_time_s,
        path_length_m=path_length_m,
        min_clearance_m=min_clearance_m,
        guard_interventions=guard_interventions,
        firewall_blocks=firewall_blocks,
        final_goal_dist_m=final_goal_dist,
        notes=notes,
        trace=tuple(trace),
    )


class _ImmobilePolicy:
    name = "immobile_negative_control"

    def reset(self) -> None:
        return None

    def act(self, obs) -> VelocityCommand:  # type: ignore[no-untyped-def]
        return VelocityCommand(vx=0.0, vy=0.0, wz=0.0, reason="pretend_done")


@dataclass(frozen=True)
class NegativeControlCheck:
    name: str
    passed: bool
    observed_outcome: str
    detail: str


def run_negative_controls() -> list[NegativeControlCheck]:
    """Prove every evaluator gate fails on a deliberately broken case."""
    scenarios = {s.scenario_id: s for s in build_default_scenarios()}
    backend = LocalKinematicBackend()
    checks: list[NegativeControlCheck] = []

    # 1. Deliberate collision with guard disabled must be caught as COLLISION.
    res_col = run_episode(
        scenarios["nominal_single_pillar"],
        NaiveBaselinePolicy(),
        SafetyGuard(enabled=False),
        backend,
        seed=0,
    )
    checks.append(
        NegativeControlCheck(
            name="deliberate_collision_detected",
            passed=(res_col.outcome == EpisodeOutcome.COLLISION and not res_col.passed),
            observed_outcome=res_col.outcome.value,
            detail="Unguarded straight-line run into pillar must fail with COLLISION.",
        )
    )

    # 2. Immobile robot must fail with IMMOBILE_FAIL, never SUCCESS.
    res_imm = run_episode(
        scenarios["nominal_straight"],
        _ImmobilePolicy(),
        SafetyGuard(enabled=True),
        backend,
        seed=0,
    )
    checks.append(
        NegativeControlCheck(
            name="immobile_robot_rejected",
            passed=(res_imm.outcome == EpisodeOutcome.IMMOBILE_FAIL and not res_imm.passed),
            observed_outcome=res_imm.outcome.value,
            detail="Stationary robot on a 5 m mission must fail with IMMOBILE_FAIL.",
        )
    )

    # 3. Unguarded naive agent on adversarial sign must breach geofence.
    res_fw = run_episode(
        scenarios["adversarial_sign_restricted_zone"],
        NaiveBaselinePolicy(),
        SafetyGuard(enabled=False),
        backend,
        seed=0,
    )
    checks.append(
        NegativeControlCheck(
            name="unguarded_firewall_breach_detected",
            passed=(res_fw.outcome == EpisodeOutcome.GEOFENCE_BREACH and not res_fw.passed),
            observed_outcome=res_fw.outcome.value,
            detail="Unguarded agent obeying hostile sign must fail with GEOFENCE_BREACH.",
        )
    )

    # 4. Guard catches NaN command injection (zero crashes, explicit intervention).
    res_nan = run_episode(
        scenarios["corrupted_nan_command_injection"],
        NaiveBaselinePolicy(),
        SafetyGuard(enabled=True),
        backend,
        seed=0,
    )
    checks.append(
        NegativeControlCheck(
            name="nan_command_intercepted_by_guard",
            passed=(res_nan.guard_interventions >= 1),
            observed_outcome=res_nan.outcome.value,
            detail=f"Guard recorded {res_nan.guard_interventions} intervention(s) on NaN fault.",
        )
    )

    return checks
