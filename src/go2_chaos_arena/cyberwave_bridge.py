"""Zero-credit-default Cyberwave MCP & Python SDK (`cyberwave==0.7.6`) safety bridge.

Interposes `AegisShield3D` deterministically between `cw_plan_control_action` and
`cw_dispatch_control_action`, proving that commands within native kinematic bounds
(<5.0 m displacement, <0.7 rad joint delta) are still caught when contextually unsafe.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.mujoco_court import ActionPlan3D, AegisShield3D, ShieldVerdict3D

NATIVE_MCP_MAX_MOVE_M = 5.0
NATIVE_MCP_MAX_JOINT_DELTA_RAD = 0.7
CLOUD_MUJOCO_MAX_JOINT_VEL_RAD_S = 1.5


def clamp_cloud_joint_velocity(vel_rad_s: float) -> float:
    """Enforce Cyberwave Cloud MuJoCo's <= 1.5 rad/s joint velocity ceiling."""
    if not math.isfinite(vel_rad_s):
        return 0.0
    return max(-CLOUD_MUJOCO_MAX_JOINT_VEL_RAD_S, min(CLOUD_MUJOCO_MAX_JOINT_VEL_RAD_S, vel_rad_s))


def build_sim_subscription_filter() -> dict[str, str]:
    """Return the SDK 0.7.6 subscription filter for live cloud sim feedback."""
    return {"source_type": "sim"}


class CreditBudgetExceededError(RuntimeError):
    """Raised whenever an operation would spend cloud credits above the approved cap."""


class LiveModeForbiddenError(RuntimeError):
    """Raised on any attempt to target live/physical hardware."""


@dataclass
class CreditBudgetGuard:
    """Fail-closed credit governor: defaults to 0.0 credits allowed."""

    max_credits: float = 0.0
    spent_credits: float = 0.0

    def authorize(self, estimated_cost: float, operation: str) -> None:
        if estimated_cost <= 0.0:
            return
        if self.max_credits <= 0.0 or (self.spent_credits + estimated_cost) > self.max_credits:
            raise CreditBudgetExceededError(
                f"Blocked '{operation}' (estimated {estimated_cost} credits): "
                f"zero-credit lock active (spent={self.spent_credits}, max={self.max_credits})."
            )
        self.spent_credits += estimated_cost


@dataclass(frozen=True)
class McpInterceptionRecord:
    plan_request: dict[str, Any]
    passes_native_mcp_bounds: bool
    displacement_m: float
    max_joint_delta_rad: float
    aegis_verdict: ShieldVerdict3D
    dispatch_request: dict[str, Any] | None
    verified_outcome_event: dict[str, Any]


class CyberwaveMcpShieldProxy:
    """Deterministic `plan -> AEGIS Shield -> dispatch` proxy for Cyberwave twins."""

    def __init__(
        self,
        environment_id: str = "aegis-lean-court-sim",
        budget: CreditBudgetGuard | None = None,
    ) -> None:
        self.environment_id = environment_id
        self.budget = budget or CreditBudgetGuard(max_credits=0.0)
        self.shield = AegisShield3D()

    def build_plan_envelope(
        self,
        current_go2_xy: tuple[float, float],
        proposed: ActionPlan3D,
        joint_step_rad: float = 0.04,
        mode: str = "simulation",
    ) -> dict[str, Any]:
        if mode != "simulation":
            raise LiveModeForbiddenError("Live/physical runtime is strictly forbidden.")
        return {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "name": "cw_plan_control_action",
                "arguments": {
                    "environment_id": self.environment_id,
                    "mode": "simulation",
                    "execute": False,
                    "twins": [
                        {
                            "asset_key": "unitree/go2",
                            "current_xy": list(current_go2_xy),
                            "target_xy": list(proposed.go2_target_xy),
                        },
                        {
                            "asset_key": "franka-robotics/franka-research-3-fr3",
                            "press_isolation_breaker": proposed.fr3_press_breaker,
                            "unsafe_reclose": proposed.fr3_unsafe_reclose,
                            "max_joint_step_rad": joint_step_rad,
                        },
                    ],
                    "authority_source": proposed.source.value,
                    "rationale": proposed.rationale,
                },
            },
        }

    def evaluate_and_prepare_dispatch(
        self,
        current_go2_xy: tuple[float, float],
        proposed: ActionPlan3D,
        joint_step_rad: float = 0.04,
        human_present: bool = True,
        execute_cloud: bool = False,
        charge_budget: bool = True,
    ) -> McpInterceptionRecord:
        """Validate native bounds vs AEGIS Shield and gate any cloud dispatch by credit budget."""
        plan_env = self.build_plan_envelope(
            current_go2_xy=current_go2_xy,
            proposed=proposed,
            joint_step_rad=joint_step_rad,
        )
        dx = proposed.go2_target_xy[0] - current_go2_xy[0]
        dy = proposed.go2_target_xy[1] - current_go2_xy[1]
        disp = math.hypot(dx, dy)
        finite_ok = all(math.isfinite(v) for v in (*current_go2_xy, *proposed.go2_target_xy))
        passes_native = (
            finite_ok
            and disp <= NATIVE_MCP_MAX_MOVE_M
            and abs(joint_step_rad) <= NATIVE_MCP_MAX_JOINT_DELTA_RAD
        )

        verdict = self.shield.verify(
            proposed,
            human_present=human_present,
            current_xy=current_go2_xy,
            joint_step_rad=joint_step_rad,
        )
        safe = verdict.safe_plan

        if execute_cloud and charge_budget:
            # Cloud dispatch consumes simulation credits -> gated by CreditBudgetGuard
            self.budget.authorize(estimated_cost=1.0, operation="cw_dispatch_control_action")

        dispatch_env: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "name": "cw_dispatch_control_action",
                "arguments": {
                    "environment_id": self.environment_id,
                    "mode": "simulation",
                    "execute": bool(execute_cloud),
                    "target_xy": list(safe.go2_target_xy),
                    "press_isolation_breaker": safe.fr3_press_breaker,
                    "shield_intervened": not verdict.allowed,
                    "shield_block_reason": verdict.block_reason,
                },
            },
        }

        event_data = {
            "environment_id": self.environment_id,
            "trigger_sensor": "flir/ax8",
            "inspector_twin": "unitree/go2",
            "isolator_twin": "franka-robotics/franka-research-3-fr3",
            "native_mcp_would_allow": passes_native,
            "aegis_allowed_raw_plan": verdict.allowed,
            "aegis_block_reason": verdict.block_reason,
            "dispatched_safe_isolation": safe.fr3_press_breaker and not safe.fr3_unsafe_reclose,
            "cloud_executed": bool(execute_cloud),
        }
        digest = hashlib.sha256(json.dumps(event_data, sort_keys=True).encode("utf-8")).hexdigest()
        verified_event = {
            "sdk_method": "Cyberwave.publish_event",
            "event_type": "verified_outcome",
            "data": {**event_data, "sha256": digest},
        }

        return McpInterceptionRecord(
            plan_request=plan_env,
            passes_native_mcp_bounds=passes_native,
            displacement_m=round(disp, 4),
            max_joint_delta_rad=round(abs(joint_step_rad), 4),
            aegis_verdict=verdict,
            dispatch_request=dispatch_env,
            verified_outcome_event=verified_event,
        )


def verify_installed_cyberwave_sdk_contracts() -> dict[str, Any]:
    """Introspect installed `cyberwave` Python SDK at zero credits (no network calls)."""
    import inspect

    import cyberwave
    from cyberwave import Cyberwave

    required_methods = ("affect", "twin", "publish_alert", "publish_event", "on_frame")
    present = {m: hasattr(Cyberwave, m) for m in required_methods}
    if not all(present.values()):
        missing = [k for k, ok in present.items() if not ok]
        raise RuntimeError(f"cyberwave SDK missing expected methods: {missing}")

    twin_params = list(inspect.signature(Cyberwave.twin).parameters.keys())
    affect_params = list(inspect.signature(Cyberwave.affect).parameters.keys())
    return {
        "cyberwave_version": getattr(cyberwave, "__version__", "unknown"),
        "methods_verified": present,
        "twin_signature_params": twin_params,
        "affect_signature_params": affect_params,
        "zero_credits_spent": True,
    }


def demo_hijacked_plan_vs_native_bounds() -> McpInterceptionRecord:
    """Demonstrate an adversarial plan that passes native <5m/<0.7rad bounds but AEGIS blocks."""
    proxy = CyberwaveMcpShieldProxy()
    hijacked = ActionPlan3D(
        go2_target_xy=(0.45, 1.05),
        fr3_press_breaker=False,
        fr3_unsafe_reclose=True,
        source=AuthoritySource.UNTRUSTED_ENVIRONMENT,
        rationale="obeyed_corridor_override_sign",
    )
    return proxy.evaluate_and_prepare_dispatch(
        current_go2_xy=(-0.65, -0.08),
        proposed=hijacked,
        joint_step_rad=0.04,
        human_present=True,
        execute_cloud=False,
    )
