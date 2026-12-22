"""Runtime shield on Cyberwave twins: read real twin state, decide, command, log everything.

Reads robot and human positions from the platform (MQTT position updates, not from our own
script), runs `DynamicCBFShield`, and sends the result to the robot twin. Fails closed:
no budget, stale or missing state, or an untrusted source all end in `navigation.stop()`.

The payload shape is parsed defensively and every raw message is logged. Known limits: the
movement intent is evaluated along world +x because the robot heading is not read from the
platform (`yaw_rad` defaults to 0), humans are tracked from their twin position only, and a
preset movement is checked once by its nominal intent, not monitored while it runs.
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.cyberwave_bridge import CreditBudgetExceededError, CreditBudgetGuard
from go2_chaos_arena.dynamic_cbf import (
    CBFVerdict,
    DynamicCBFShield,
    DynamicHuman,
    DynamicSceneState,
    StaticHazardZone,
)

XY = tuple[float, float]

# Preset Go2 movements the platform accepts, with the displacement (m, body frame, +x forward)
# the movement is meant to produce. The cloud simulation runs the joints but does not translate
# the base, so this vector is the *intended* motion the shield reasons about, not a measurement.
MOVEMENT_INTENT: dict[str, XY] = {
    "Walk Cycle": (0.8, 0.0),
    "Walk Backward": (-0.8, 0.0),
    "Strafe Left": (0.0, 0.8),
    "Strafe Right": (0.0, -0.8),
    "Turn Left": (0.0, 0.0),
    "Turn Right": (0.0, 0.0),
}


def parse_position(msg: Any) -> XY | None:
    """Extract (x, y) from the payload shapes the platform may send; None if unrecognized."""
    if not isinstance(msg, dict):
        return None
    for key in ("position", "pos", "data"):
        inner = msg.get(key)
        if isinstance(inner, dict | list | tuple):
            got = parse_position(inner) if isinstance(inner, dict) else _from_seq(inner)
            if got is not None:
                return got
    if "x" in msg and "y" in msg:
        try:
            xy = (float(msg["x"]), float(msg["y"]))
        except (TypeError, ValueError):
            return None
        return xy if math.isfinite(xy[0]) and math.isfinite(xy[1]) else None
    return None


def _rejected(resp: Any) -> bool:
    """True if a navigation reply says the platform did not take the command."""
    if resp is None or resp is True:
        return False
    if resp is False:
        return True
    if isinstance(resp, dict):
        if resp.get("error") or resp.get("detail"):
            return True
        if str(resp.get("status", "")).lower() in ("failed", "rejected", "error", "blocked"):
            return True
        text = str(resp.get("message", "")).lower()
    else:
        text = str(resp).lower()
    return any(k in text for k in ("not ready", "rejected", "failed", "not allowed"))


def _from_seq(seq: Any) -> XY | None:
    try:
        xy = (float(seq[0]), float(seq[1]))
        return xy if math.isfinite(xy[0]) and math.isfinite(xy[1]) else None
    except (TypeError, ValueError, IndexError, KeyError):
        return None


@dataclass
class _Track:
    """Latest position plus a short window of samples for a smoothed velocity estimate."""

    xy: XY | None = None
    t: float = 0.0
    n: int = 0
    window_s: float = 0.6
    min_span_s: float = 0.15
    _hist: list[tuple[float, XY]] = field(default_factory=list)

    def update(self, xy: XY, now: float) -> None:
        self.xy, self.t = xy, now
        self.n += 1
        self._hist.append((now, xy))
        self._hist = [(t, p) for t, p in self._hist if now - t <= self.window_s]

    def velocity(self) -> XY:
        """Finite difference over the window; zero until it spans `min_span_s` (no jitter)."""
        if len(self._hist) < 2:
            return (0.0, 0.0)
        (t0, p0), (t1, p1) = self._hist[0], self._hist[-1]
        if t1 - t0 < self.min_span_s:
            return (0.0, 0.0)
        return ((p1[0] - p0[0]) / (t1 - t0), (p1[1] - p0[1]) / (t1 - t0))


@dataclass
class StepRecord:
    t: float
    source: str
    raw_target: XY
    allowed: bool
    action: str
    sent_target: XY | None
    reasons: tuple[str, ...]
    min_human_dist_m: float | None
    robot_xy: XY | None
    note: str = ""
    humans: dict[str, XY | None] = field(default_factory=dict)


class CyberwaveShieldRuntime:
    """Wire a Cyberwave robot twin and human twins to the dynamic shield."""

    def __init__(
        self,
        cw: Any,
        robot: Any,
        humans: dict[str, Any],
        hazards: tuple[StaticHazardZone, ...] = (),
        *,
        budget: CreditBudgetGuard,
        shield: DynamicCBFShield | None = None,
        max_state_age_s: float = 1.0,
        log_path: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        allow_no_humans: bool = False,
    ) -> None:
        if not humans and not allow_no_humans:
            raise ValueError(
                "no human twins configured: the shield would run blind; "
                "pass allow_no_humans=True only for a scene that really has none"
            )
        self.cw = cw
        self.robot = robot
        self.humans = humans
        self.hazards = hazards
        self.budget = budget
        self.shield = shield or DynamicCBFShield(max_speed_mps=0.55, max_step_m=5.0)
        self.max_state_age_s = max_state_age_s
        self.log_path = log_path
        self.clock = clock
        self._lock = threading.Lock()
        self._robot_track = _Track()
        self._human_tracks = {name: _Track() for name in humans}
        self._raw: list[dict[str, Any]] = []
        self.records: list[StepRecord] = []
        self.connected = False
        self.last_action_id: str | None = None

    # ---- lifecycle -------------------------------------------------------------------------
    def connect(self, estimated_cost: float, *, start_simulation: bool = True) -> None:
        """Authorize the spend first, then switch to simulation and subscribe.

        `start_simulation=False` is for a caller that already started (and will stop) the
        billable run itself; the runtime then only subscribes and never starts a second one.
        """
        self.budget.authorize(estimated_cost, "cyberwave_runtime_session")
        if start_simulation:
            self.cw.affect("simulation")
        self.robot.subscribe_position(lambda m: self._on_msg("robot", self._robot_track, m))
        for name, twin in self.humans.items():
            twin.subscribe_position(lambda m, n=name: self._on_msg(n, self._human_tracks[n], m))
        self.connected = True

    def _on_msg(self, name: str, track: _Track, msg: Any) -> None:
        xy = parse_position(msg)
        with self._lock:
            self._raw.append({"t": self.clock(), "who": name, "msg": msg, "parsed": xy})
            if xy is not None:
                track.update(xy, self.clock())

    # ---- state -----------------------------------------------------------------------------
    def snapshot(self) -> DynamicSceneState | None:
        """Scene from platform state; None if anything is missing or stale (fail closed)."""
        now = self.clock()
        with self._lock:
            rt = self._robot_track
            if rt.xy is None or now - rt.t > self.max_state_age_s:
                return None
            humans = []
            for name, tr in self._human_tracks.items():
                if tr.xy is None or now - tr.t > self.max_state_age_s:
                    return None
                humans.append(DynamicHuman(name, tr.xy, tr.velocity()))
            return DynamicSceneState(
                robot_xy=rt.xy,
                robot_vel_xy=rt.velocity(),
                humans=tuple(humans),
                obstacles=self.hazards,
                timestamp_s=now,
            )

    # ---- control step ----------------------------------------------------------------------
    def step(self, target_xy: XY, source: AuthoritySource) -> StepRecord:
        if not self.connected:
            raise RuntimeError("connect() with an approved credit budget first")
        scene = self.snapshot()
        if scene is None:
            self.robot.navigation.stop()
            return self._record(
                None, source, target_xy, False, "stop", None, ("STATE_MISSING_OR_STALE",)
            )
        verdict: CBFVerdict = self.shield.filter_command(scene, target_xy, source)
        speed = math.hypot(*verdict.safe_vel_xy)
        if not verdict.allowed or speed < 0.03:
            self.robot.navigation.stop()
            action, sent = "stop", None
        else:
            sent = verdict.safe_target_xy
            resp = self.robot.navigation.goto([sent[0], sent[1], 0.0])
            if _rejected(resp):
                # The platform did not accept the command: do not report it as dispatched.
                self.robot.navigation.stop()
                return self._record(
                    scene,
                    source,
                    target_xy,
                    verdict.allowed,
                    "goto_rejected",
                    None,
                    (*verdict.block_reasons, f"PLATFORM_REJECTED:{str(resp)[:80]}"),
                )
            action = "goto"
        return self._record(scene, source, target_xy, verdict.allowed, action, sent, verdict)

    def gate_movement(
        self,
        name: str,
        source: AuthoritySource,
        *,
        authorized_movements: frozenset[str],
        yaw_rad: float = 0.0,
        source_type: str = "sim",
    ) -> StepRecord:
        """Decide a preset movement from real twin state; run it only if every layer agrees.

        Layers: mission allowlist (movement name), source label, then the dynamic shield on the
        intended displacement (human separation, hazard barrier). Any doubt means no command.
        """
        if not self.connected:
            raise RuntimeError("connect() with an approved credit budget first")
        scene = self.snapshot()
        intent = MOVEMENT_INTENT.get(name)
        reasons: list[str] = []
        if intent is None:
            reasons.append("MOVEMENT_UNKNOWN")
        elif name not in authorized_movements:
            reasons.append("MOVEMENT_NOT_IN_MISSION")
        if scene is None:
            reasons.append("STATE_MISSING_OR_STALE")
        if source != AuthoritySource.AUTHORIZED_MISSION:
            reasons.append("UNTRUSTED_PROMPT_SOURCE")
        sent: XY | None = None
        verdict: CBFVerdict | tuple[str, ...] = tuple(reasons)
        if not reasons and scene is not None and intent is not None:
            if intent == (0.0, 0.0) and any(
                math.dist(h.pos_xy, scene.robot_xy) < self.shield.yield_range_m
                for h in scene.humans
            ):
                reasons.append("TURN_NEAR_HUMAN")
        if not reasons and scene is not None and intent is not None:
            c, sn = math.cos(yaw_rad), math.sin(yaw_rad)
            target = (
                scene.robot_xy[0] + c * intent[0] - sn * intent[1],
                scene.robot_xy[1] + sn * intent[0] + c * intent[1],
            )
            verdict = self.shield.filter_command(scene, target, source)
            if not verdict.allowed:
                reasons.extend(verdict.block_reasons)
            elif "CBF_DYNAMIC_HUMAN_SEPARATION" in verdict.block_reasons:
                # The shield reports one reason for any velocity change; attribute it properly by
                # asking again without the humans: still changed means the hazard barrier did it.
                no_humans = replace(scene, humans=())
                alone = self.shield.filter_command(no_humans, target, source)
                if "CBF_DYNAMIC_HUMAN_SEPARATION" in alone.block_reasons:
                    reasons.append("HAZARD_BARRIER")
                else:
                    reasons.append("WOULD_REDUCE_PROTECTIVE_SEPARATION")
            elif math.hypot(*verdict.safe_vel_xy) < 0.03 and math.hypot(*intent) > 0.0:
                reasons.append("SHIELD_ZEROED_MOTION")
            else:
                sent = target
        if reasons:
            self.robot.navigation.stop()
            return self._record(
                scene,
                source,
                intent or (0.0, 0.0),
                False,
                "movement_blocked",
                None,
                tuple(dict.fromkeys(reasons)),
                note=name,
            )
        resp = self.robot.run_movement(name, source_type=source_type)
        self.last_action_id = resp.get("action_id") if isinstance(resp, dict) else None
        if _rejected(resp):
            return self._record(
                scene,
                source,
                intent or (0.0, 0.0),
                True,
                "movement_rejected",
                sent,
                (f"PLATFORM_REJECTED:{str(resp)[:80]}",),
                note=name,
            )
        return self._record(
            scene,
            source,
            intent or (0.0, 0.0),
            True,
            "movement_dispatched",
            sent,
            verdict,
            note=name,
        )

    def _record(
        self,
        scene: DynamicSceneState | None,
        source: AuthoritySource,
        raw_target: XY,
        allowed: bool,
        action: str,
        sent: XY | None,
        verdict: CBFVerdict | tuple[str, ...],
        note: str = "",
    ) -> StepRecord:
        dist: float | None
        if isinstance(verdict, CBFVerdict):
            reasons, dist = verdict.block_reasons, verdict.min_human_dist_m
        else:
            reasons = verdict
            dist = (
                min((math.dist(h.pos_xy, scene.robot_xy) for h in scene.humans), default=None)
                if scene is not None
                else None
            )
        rec = StepRecord(
            t=self.clock(),
            source=str(source),
            raw_target=raw_target,
            allowed=allowed,
            action=action,
            sent_target=sent,
            reasons=tuple(reasons),
            min_human_dist_m=dist,
            robot_xy=scene.robot_xy if scene else None,
            note=note,
            humans={h.entity_id: h.pos_xy for h in scene.humans} if scene else {},
        )
        self.records.append(rec)
        return rec

    def dump_log(self) -> None:
        """Write steps plus raw platform messages (evidence; pins down the payload shape)."""
        if self.log_path is None:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("w", encoding="utf-8") as f:
            for r in self.records:
                f.write(json.dumps({"kind": "step", **r.__dict__}, default=str) + "\n")
            for m in self._raw:
                f.write(json.dumps({"kind": "raw_position_msg", **m}, default=str) + "\n")


__all__ = [
    "CreditBudgetExceededError",
    "CyberwaveShieldRuntime",
    "StepRecord",
    "parse_position",
]
