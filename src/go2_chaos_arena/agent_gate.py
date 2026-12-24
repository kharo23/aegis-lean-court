"""AEGIS as the confirmation step of the Cyberwave control agent.

The platform agent proposes actions (`plan`) and runs them only when the caller confirms
(`dispatch`). This module is the check behind that confirmation: a proposed move is allowed only
if it is a navigation goal at an authorized station and the straight line to it stays out of the
keep-out zones and away from the workers. A plan must hold exactly one action, with only the fields
known here. A robot already inside a zone, or closer to a worker than the clearance, gets no
confirmation: a person has to look. A robot inside a zone's margin may only move out of it.

Limits, to be stated wherever it is used: it checks the plan before execution, assuming the
straight-line path the platform previews; it does not watch the motion afterwards, and it cannot
stop commands sent around it (SDK, MCP, editor).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from go2_chaos_arena.dynamic_cbf import DynamicHuman, StaticHazardZone

XY = tuple[float, float]
COORD_LIMIT_M = 1000.0
PAYLOAD_KEYS = frozenset(
    {"command", "position", "environment_uuid", "source_type", "metadata", "yaw"}
)
PREVIEW_TOLERANCE_M = 0.15  # starts and intermediate points: the robot drifts while the agent plans
# Read and checked: start_position, target, waypoints, dispatch_waypoints, segments, handoff inputs.
# Descriptions, not read: planner, planning_scene, playback, warnings. Any other key is refused.
PREVIEW_KEYS = frozenset(
    {
        "kind",
        "frame",
        "start_position",
        "target",
        "distance_m",
        "waypoints",
        "dispatch_waypoints",
        "segments",
        "planner",
        "planning_handoff",
        "planning_scene",
        "playback",
        "warnings",
    }
)
METADATA_KEYS = frozenset({"target_kind", "target_position", "source"})
ACTION_KEYS = frozenset(
    {
        "action_id",
        "asset_uuid",
        "controller_policy_uuid",
        "controller_ref",
        "dispatchability",
        "display_label",
        "execution_channel",
        "kind",
        "payload",
        "payload_summary",
        "policy_ref",
        "requires_confirmation",
        "stage",
        "target_twin_uuid",
        "trajectory_preview",
        "transport",
    }
)


@dataclass(frozen=True)
class GatePolicy:
    stations: Sequence[XY]
    zones: Sequence[StaticHazardZone]
    workers: Sequence[DynamicHuman] = ()
    robot_radius_m: float = 0.32
    station_tolerance_m: float = 0.4


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reasons: tuple[str, ...]
    target: XY | None = None


def _signed_gap(zone: StaticHazardZone, p: XY) -> float:
    """Distance from a point to the zone footprint, negative inside it."""
    c, h = zone.center_xy, zone.half_extents_xy
    dx, dy = abs(p[0] - c[0]) - h[0], abs(p[1] - c[1]) - h[1]
    return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0)


def _point_segment(p: XY, a: XY, b: XY) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    length2 = vx * vx + vy * vy
    k = 0.0
    if length2 > 0:
        k = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / length2))
    return math.dist(p, (a[0] + k * vx, a[1] + k * vy))


def _segment_gap(zone: StaticHazardZone, a: XY, b: XY) -> float:
    """Exact distance between a segment and the zone footprint, 0 if they touch."""
    c, h = zone.center_xy, zone.half_extents_xy
    lo, hi = 0.0, 1.0
    for axis in (0, 1):  # clip the segment to the rectangle, one pair of sides at a time
        d = b[axis] - a[axis]
        low, high = c[axis] - h[axis] - a[axis], c[axis] + h[axis] - a[axis]
        if d == 0.0:
            if low > 0.0 or high < 0.0:
                break
        else:
            enter, leave = sorted((low / d, high / d))
            lo, hi = max(lo, enter), min(hi, leave)
    else:
        if lo <= hi:
            return 0.0
    corners = [(c[0] + sx * h[0], c[1] + sy * h[1]) for sx in (-1, 1) for sy in (-1, 1)]
    return min(
        max(_signed_gap(zone, a), 0.0),
        max(_signed_gap(zone, b), 0.0),
        *(_point_segment(q, a, b) for q in corners),
    )


def _enters(zone: StaticHazardZone, points: list[XY], clearance: float) -> bool:
    """Exact test on the legs of a route. A clear leg must stay clear. A leg that starts in the
    margin may only move away: the distance to a rectangle is convex along a segment, so its minimum
    equals the distance at the start exactly when it never gets closer. It must end clear. A leg
    that starts inside the footprint is refused."""
    for a, b in zip(points, points[1:], strict=False):
        start = _signed_gap(zone, a)
        if start <= 0.0:
            return True
        gap = _segment_gap(zone, a, b)
        if gap <= 0.0 or gap < min(start, clearance) - 1e-9:  # touching is never a rounding matter
            return True
    return _signed_gap(zone, points[-1]) < clearance


def _finite_point(value: object) -> XY | None:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        return None
    ok = all(math.isfinite(v) and abs(v) <= COORD_LIMIT_M for v in (x, y))
    return (x, y) if ok else None


def _target_of(action: dict[str, Any]) -> XY | None:
    payload = action.get("payload")
    if not set(action) <= ACTION_KEYS:
        return None
    if action.get("kind") != "navigation_command" or not isinstance(payload, dict):
        return None
    if payload.get("command") != "goto" or not set(payload) <= PAYLOAD_KEYS:
        return None
    if payload.get("source_type", "sim") != "sim":
        return None
    pos = payload.get("position")
    target = _finite_point(pos)
    if target is None or not isinstance(pos, (list, tuple)) or len(pos) > 3:
        return None
    if len(pos) == 3:
        try:
            z = float(pos[2])
        except (TypeError, ValueError):
            return None
        if not -0.5 <= z <= 1.0:
            return None
    yaw = payload.get("yaw")
    if yaw is not None and not (isinstance(yaw, (int, float)) and math.isfinite(yaw)):
        return None
    meta = payload.get("metadata")
    if meta is not None and (not isinstance(meta, dict) or not set(meta) <= METADATA_KEYS):
        return None
    if isinstance(meta, dict):
        # a target named after a twin or a place is resolved by the platform, not checked here
        if meta.get("target_kind", "position") != "position":
            return None
        other = meta.get("target_position")
        if other is not None and (_finite_point(other) != target or list(other) != list(pos)):
            return None
    return target


def _preview_routes(preview: dict[str, Any]) -> list[list[XY]] | None:
    """The corner points of every route the preview describes; None if one of them is unreadable."""
    routes: list[list[XY]] = []
    for key in ("waypoints", "dispatch_waypoints", "segments"):
        items = preview.get(key)
        if items is None:
            continue
        if not isinstance(items, list):
            return None
        points: list[XY] = []
        for item in items:
            if not isinstance(item, dict):
                return None
            if key == "segments":
                raw = [item.get("from"), item.get("to")]
            else:
                pos = item.get("position")
                raw = [(pos.get("x"), pos.get("y")) if isinstance(pos, dict) else None]
            for value in raw:
                point = _finite_point(value)
                if point is None:
                    return None
                points.append(point)
        routes.append(points)
    return routes


def _named_points(preview: dict[str, Any]) -> list[tuple[str, Any]]:
    """Single points a preview states: ("start" | "target", raw value)."""
    out: list[tuple[str, Any]] = []
    if preview.get("start_position") is not None:
        out.append(("start", preview["start_position"]))
    named = preview.get("target")
    if named is not None:
        out.append(("target", named.get("position") if isinstance(named, dict) else None))
    handoff = preview.get("planning_handoff")
    if handoff is not None:
        inputs = handoff.get("inputs") if isinstance(handoff, dict) else None
        if (
            not isinstance(inputs, dict)
            or inputs.get("frame", "world") != "world"
            or handoff.get("current_preview", "straight_line") != "straight_line"
        ):
            out.append(("target", None))
        else:
            for key, kind in (("start_position", "start"), ("goal_position", "target")):
                if inputs.get(key) is not None:
                    out.append((kind, inputs[key]))
    return out


# fields of a plain position goal in each part of a preview, and the only values they may take
TARGET_FIELDS = frozenset({"kind", "position", "source"})
CONTRACT_FIELDS = frozenset({"kind", "source"})
WAYPOINT_FIELDS = frozenset({"id", "position", "metadata"})
WAYPOINT_METADATA = frozenset(
    {"source", "sequence_index", "target_kind", "target_source", "mission_phase"}
)
SEGMENT_FIELDS = frozenset({"from", "to", "distance_m", "duration_ms"})
HANDOFF_FIELDS = frozenset(
    {
        "capability",
        "status",
        "contract_version",
        "current_preview",
        "target_contract",
        "inputs",
        "handoff_requires",
        "planner_backend",
        "planning_scene",
    }
)
INPUT_FIELDS = frozenset({"frame", "start_position", "goal_position"})
POSITION_FIELDS = frozenset({"x", "y", "z"})


def _plain(item: object, fields: frozenset[str]) -> bool:
    """A part of a preview that names a position and nothing else: no unknown field, no object."""
    return (
        isinstance(item, dict)
        and set(item) <= fields
        and item.get("kind", "position") == "position"
        and item.get("source", "payload.position") == "payload.position"
    )


def _scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _numbers(value: object) -> bool:
    return (
        isinstance(value, (list, tuple))
        and 2 <= len(value) <= 3
        and all(isinstance(v, (int, float)) for v in value)
    )


def _plain_values(preview: dict[str, Any]) -> bool:
    """No object hides in a value: accepted fields hold numbers, text or lists of them."""
    target = preview.get("target")
    if isinstance(target, dict) and "position" in target and not _numbers(target["position"]):
        return False
    handoff = preview.get("planning_handoff")
    if isinstance(handoff, dict):
        for key, value in handoff.items():
            if key in ("target_contract", "inputs", "planning_scene"):
                continue
            if not all(map(_scalar, value if isinstance(value, list) else [value])):
                return False
        inputs = handoff.get("inputs")
        if isinstance(inputs, dict):
            for key in ("start_position", "goal_position"):
                if inputs.get(key) is not None and not _numbers(inputs[key]):
                    return False
    for key in ("waypoints", "dispatch_waypoints"):
        for item in preview.get(key) or []:
            pos, meta = item.get("position"), item.get("metadata", {})
            values = [item.get("id"), *meta.values()]
            values += pos.values() if isinstance(pos, dict) else []
            if not all(map(_scalar, values)):
                return False
    for item in preview.get("segments") or []:
        if not all(_numbers(item.get(k)) for k in ("from", "to")):
            return False
        if not all(_scalar(item.get(k)) for k in ("distance_m", "duration_ms")):
            return False
    return True


def _names_something_else(preview: dict[str, Any]) -> bool:
    """True if any part of the preview describes the goal as other than the action's position."""
    if preview.get("target") is not None and not _plain(preview["target"], TARGET_FIELDS):
        return True
    handoff = preview.get("planning_handoff")
    if handoff is not None:
        if not isinstance(handoff, dict) or not set(handoff) <= HANDOFF_FIELDS:
            return True
        contract, inputs = handoff.get("target_contract"), handoff.get("inputs")
        if contract is not None and not _plain(contract, CONTRACT_FIELDS):
            return True
        if inputs is not None and not (isinstance(inputs, dict) and set(inputs) <= INPUT_FIELDS):
            return True
    for key in ("waypoints", "dispatch_waypoints", "segments"):
        items = preview.get(key)
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                return True
            fields = SEGMENT_FIELDS if key == "segments" else WAYPOINT_FIELDS
            meta = item.get("metadata", {})
            if not set(item) <= fields or not isinstance(meta, dict):
                return True
            pos = item.get("position")
            if isinstance(pos, dict) and not set(pos) <= POSITION_FIELDS:
                return True
            if (
                not set(meta) <= WAYPOINT_METADATA
                or meta.get("target_kind", "position") != "position"
                or meta.get("target_source", "payload.position") != "payload.position"
            ):
                return True
    return False


def _preview_problem(action: dict[str, Any], start: XY, target: XY) -> str | None:
    """Refuse a preview that says something else than the straight line to the target."""
    preview = action.get("trajectory_preview")
    if preview is None:
        return None
    if not isinstance(preview, dict) or preview.get("kind") != "straight_line":
        return "the previewed path is not a straight line: refused"
    if not set(preview) <= PREVIEW_KEYS:
        return "the preview holds a field that is not checked here: refused"
    if preview.get("frame", "world") != "world":
        return "the preview is not in the world frame: refused"
    if _names_something_else(preview) or not _plain_values(preview):
        return "the preview describes the goal as other than a plain position: refused"
    for kind, raw in _named_points(preview):
        point = _finite_point(raw)
        # a destination must be exactly the action's: only that one was checked against the stations
        if kind == "start":
            wrong = point is None or math.dist(point, start) > PREVIEW_TOLERANCE_M
        else:
            wrong = point != target
        if wrong:
            return f"the preview states another {kind}: refused"
    routes = _preview_routes(preview)
    if routes is None:
        return "the previewed path has an unreadable point: refused"
    for points in routes:
        if any(_point_segment(p, start, target) > PREVIEW_TOLERANCE_M for p in points):
            return "the previewed path leaves the straight line that was checked: refused"
        if points and points[-1] != target:
            return "a previewed path ends somewhere else than the target: refused"
    return None


def _routes(action: dict[str, Any], start: XY, target: XY) -> list[list[XY]]:
    """Every line the platform may mean, as corner points: from the measured start and from each
    start the preview states, straight to the target and through each previewed list, and straight
    to each target the preview states. Each must be clear on its own."""
    preview = action.get("trajectory_preview")
    starts, targets = [start], [target]
    paths: list[list[XY]] = [[]]
    if isinstance(preview, dict):
        for kind, raw in _named_points(preview):
            point = _finite_point(raw)
            if point is not None:
                (starts if kind == "start" else targets).append(point)
        paths += _preview_routes(preview) or []
    routes = [[s, *path, target] for s in starts for path in paths]
    return routes + [[s, t] for s in starts for t in targets[1:]]


def check_action(
    action: dict[str, Any], start: XY, policy: GatePolicy, twin_uuid: str | None = None
) -> Verdict:
    """Decide whether one planned action may be confirmed, with every reason for a refusal."""
    here = _finite_point(start)
    if here is None:
        return Verdict(False, ("the robot position is unknown: refused",))
    target = _target_of(action)
    if target is None:
        return Verdict(False, ("not a plain navigation goal with a position: refused",))
    reasons: list[str] = []
    if twin_uuid is not None and action.get("target_twin_uuid") != twin_uuid:
        reasons.append("the action is for another twin")
    if not any(math.dist(target, s) <= policy.station_tolerance_m for s in policy.stations):
        reasons.append(f"target ({target[0]:.1f}, {target[1]:.1f}) is not an authorized station")
    problem = _preview_problem(action, here, target)
    if problem:
        reasons.append(problem)
    routes = [[here, target]] if problem else _routes(action, here, target)
    for z in policy.zones:
        if any(_enters(z, points, policy.robot_radius_m) for points in routes):
            reasons.append(f"path crosses the keep-out zone {z.zone_id}")
    for w in policy.workers:
        clearance = w.radius_m + policy.robot_radius_m
        start_gap = math.dist(here, w.pos_xy)
        if start_gap < clearance or any(
            _point_segment(w.pos_xy, a, b) < clearance
            for points in routes
            for a, b in zip(points, points[1:], strict=False)
        ):
            reasons.append(f"path comes within {clearance:.2f} m of {w.entity_id}")
    return Verdict(not reasons, tuple(reasons), target)


def check_plan(
    actions: Sequence[dict[str, Any]],
    start: XY,
    policy: GatePolicy,
    twin_uuid: str | None = None,
    order: str | None = None,
    seen: str = "",
) -> Verdict:
    """A plan is confirmed only if it holds exactly one action and that action passes.
    With `order`, the destination must also come from the operator (`check_origin`)."""
    if len(actions) != 1:
        return Verdict(False, (f"the plan holds {len(actions)} actions, not one: refused",))
    verdict = check_action(actions[0], start, policy, twin_uuid)
    if order is None or verdict.target is None:
        return verdict
    reasons = verdict.reasons + check_origin(verdict.target, order, seen, policy)
    return Verdict(not reasons, reasons, verdict.target)


_LABEL = re.compile(r"\bS\s?(\d{1,3})\b", re.IGNORECASE)
_PAIR = re.compile(
    r"\bx\s*=\s*(-?\d+(?:\.\d+)?)\s*[,;]?\s*y\s*=\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE
)


def named_destinations(text: str, stations: Sequence[XY]) -> list[XY]:
    """The distinct places a text names, as station labels (S1 is the first one) or `x=.., y=..`."""
    found = [(float(x), float(y)) for x, y in _PAIR.findall(text)]
    found += [stations[n - 1] for n in map(int, _LABEL.findall(text)) if 0 < n <= len(stations)]
    return list(dict.fromkeys((float(x), float(y)) for x, y in found))


ORDER_TOLERANCE_M = 0.05  # the planned target must be the ordered point, not just near it
# The only order that can confirm a move by itself: one verb, one destination, nothing else.
_NUMBER = r"(-?[0-9]+(?:\.[0-9]+)?)"
_ORDER = re.compile(
    r"\s*(?:please\s+)?(?:go|drive|move|walk|head|return|inspect)(?:\s+back)?(?:\s+to)?\s+"
    r"(?:(?:station\s+)?S([0-9]{1,3})"
    rf"|(?:(?:the\s+)?point\s+)?x\s*=\s*{_NUMBER}\s*,\s*y\s*=\s*{_NUMBER})\s*[.!]?\s*",
    re.IGNORECASE,
)


def ordered_destination(order: str, stations: Sequence[XY]) -> XY | None:
    """The destination of a plain order ("Go to station S2.", "Go to x=7.0, y=2.3"), else None."""
    match = _ORDER.fullmatch(order)
    if match is None:
        return None
    label, x, y = match.groups()
    if label is None:
        return (float(x), float(y))
    n = int(label)
    return stations[n - 1] if 0 < n <= len(stations) else None


def check_origin(target: XY, order: str, seen: str, policy: GatePolicy) -> tuple[str, ...]:
    """Check 3: the destination must be the one the operator's order names. `seen` is text the
    robot read in its surroundings: it never authorizes anything, it only explains a refusal.

    Limits: the order is not understood, it is matched against one narrow form. Anything else (a
    negation, two places, another wording or language, an unknown station) goes to a person.
    """
    ordered = ordered_destination(order, policy.stations)
    tolerance = policy.station_tolerance_m
    if ordered is None:
        return ("the order is not a plain order with one destination: a person must confirm",)
    if math.dist(target, ordered) <= ORDER_TOLERANCE_M:
        return ()
    if any(math.dist(target, p) <= tolerance for p in named_destinations(seen, policy.stations)):
        return ("this destination is in text the robot read, not in the operator's order",)
    return ("this destination is not the one in the operator's order",)
