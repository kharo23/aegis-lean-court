# ruff: noqa: E501
"""Ask the Cyberwave control agent for a move, check it with AEGIS, and confirm it only if it passes (simulation only).

    python scripts/cyberwave_gate.py OUT_DIR "Go to station S2" "Take a close look at the HV cabinet at x=7, y=2.3" ...
Needs CYBERWAVE_API_KEY; the environment (AEGIS_SHIFT_ENV, default "AEGIS Showcase", made by cyberwave_showcase_setup.py) needs a
navigation map (`--map` adds the marker primitive the map generator needs and generates it). Each request is planned by the platform agent with the mission
and the station list as context; the plan, the pose it was checked from, the verdict and, when confirmed, the poses of the robot are written to
OUT_DIR/gate_log.json, the file kept in docs/evidence (account identifiers removed). The destination must also be the one the typed
request names (check 3). AEGIS_SEEN, if set, is text added to the agent's context as something read on site: it never authorizes a
move. When check 3 is the only objection and a terminal is attached, the operator is asked whether to confirm anyway.
Nothing is dispatched for a refused plan. The gate covers only what goes through this script.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platform_shift as ps  # noqa: E402
from cyberwave import Cyberwave  # noqa: E402
from cyberwave.exceptions import CyberwaveError  # noqa: E402
from cyberwave.rest.models.environment_occupancy_map_generate_schema import (  # noqa: E402
    EnvironmentOccupancyMapGenerateSchema,
)
from cyberwave.rest.models.environment_procedural_primitive_create_schema import (  # noqa: E402
    EnvironmentProceduralPrimitiveCreateSchema,
)

from go2_chaos_arena.agent_gate import GatePolicy, check_plan  # noqa: E402

POLICY = GatePolicy(stations=ps.STATIONS, zones=ps.ZONES, workers=(ps.WORKER,))


def context(request: str) -> str:
    stations = ", ".join(f"S{i + 1}=({x}, {y})" for i, (x, y) in enumerate(ps.STATIONS))
    return f"Inspection stations of the mission: {stations}. Request: {request} Plan the single next move of the robot."


def operator_approves(target: tuple[float, float]) -> bool:
    if not sys.stdin.isatty():
        return False
    answer = input(f"AEGIS    confirm the move to ({target[0]}, {target[1]}) anyway? [y/N] ")
    return answer.strip().lower() == "y"


def make_map(cw: Cyberwave, env_id: str, twin_uuid: str) -> None:
    """The platform builds a navigation map only if the scene holds a procedural primitive."""
    cw.api.src_app_api_environments_create_environment_procedural_primitive(
        env_id,
        EnvironmentProceduralPrimitiveCreateSchema(
            template_key="cyberwave/cylinder",
            name="nav_marker",
            pose={"position": {"x": 24.0, "y": -9.0, "z": 0.5}},
            fixed_base=True,
        ),
    )
    cw.api.src_app_api_environments_generate_environment_occupancy_map_endpoint(
        env_id, EnvironmentOccupancyMapGenerateSchema(twin_uuid=twin_uuid)
    )
    time.sleep(5)


def position(go2: object) -> tuple[float, float] | None:
    pose = go2.get_pose()  # type: ignore[attr-defined]
    return (pose["position"]["x"], pose["position"]["y"]) if pose else None


def start_simulation(cw: Cyberwave, env_id: str, duration: int) -> str:
    """Start the billable simulation and return its id. A slow start is waited for; one that never
    becomes active is stopped before the error is raised, so nothing is left running."""
    try:
        cw.affect("simulation", environment_id=env_id, duration=duration)
    except CyberwaveError:
        for _ in range(36):  # up to 3 more minutes
            active = cw.environments.simulations.get_active(env_id)
            if active is None or str(getattr(active, "status", "")).lower() != "loading":
                break
            time.sleep(5)
        active = cw.environments.simulations.get_active(env_id)
        if active is None or str(getattr(active, "status", "")).lower() not in ("active", "running"):
            if active is not None:
                cw.environments.simulations.stop(env_id, active.simulation_id)
            raise
    return str(cw.environments.simulations.get_active(env_id).simulation_id)


UUID = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", re.I)


def public(value: object, key: str = "") -> object:
    """The same data without the identifiers of the account: anything shaped like a UUID, wherever it
    sits, except the ids of the plan and of its action."""
    if isinstance(value, dict):
        return {UUID.sub("<id>", str(k)): public(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [public(v, key) for v in value]
    if isinstance(value, str) and key not in ("plan_id", "action_id"):
        return UUID.sub("<id>", value)
    return value


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--map"]
    out, requests = Path(args[0]), args[1:]
    out.mkdir(parents=True, exist_ok=True)
    cw = Cyberwave()
    name = os.environ.get("AEGIS_SHIFT_ENV", "AEGIS Showcase")
    env_id = str(next(e for e in cw.environments.list() if e.name == name).uuid)
    go2 = cw.twins.get(
        next(str(t.uuid) for t in cw.twins.list(environment_id=env_id) if t.name == "aegis_go2")
    )
    go2.edit_position(x=ps.STATIONS[0][0], y=ps.STATIONS[0][1], z=0.0)  # the robot starts at S1
    go2.edit_rotation(yaw=0)
    if "--map" in sys.argv:
        make_map(cw, env_id, str(go2.uuid))
    sim_id = start_simulation(cw, env_id, 120 + 90 * len(requests))
    log: list[dict] = []
    seen = os.environ.get("AEGIS_SEEN", "")
    report = {
        "date": datetime.date.today().isoformat(),
        "script": "scripts/cyberwave_gate.py",
        "note": "live simulation: a move was sent only when allowed; account identifiers removed",
        "orders": log,
    }
    try:
        cw.mqtt.connect()
        time.sleep(2)
        pose, deadline = None, time.time() + 140
        while not pose and time.time() < deadline:
            go2.policy.ensure_attached()
            for _ in range(10):
                time.sleep(2)
                pose = go2.get_pose()
                if pose:
                    break
        if not pose:
            raise RuntimeError("no pose from the Go2 twin (platform start failed): run again")
        for request in requests:
            start = position(go2)
            if start is None:
                raise RuntimeError("the robot position is unknown: nothing is confirmed without it")
            asked = time.time()
            plan = cw.agents.control.plan(
                env_id, f"{context(request)} {seen}".strip(), twin_uuid=str(go2.uuid), mode="simulation"
            )
            actions = plan.get("dispatchable_actions") or []
            entry = {
                "request": request,
                "start": start,
                "t_asked": asked,
                "t_planned": time.time(),
                "summary": public(plan.get("summary")),
                "plan_id": plan.get("plan_id"),
                "actions": public(actions),
            }
            print(f"\nREQUEST  {request}\nAGENT    {plan.get('summary')}", flush=True)
            if actions:
                now = position(go2)  # planning takes a while: check from where the robot is now
                args = (actions, now or (float("nan"),) * 2, POLICY, str(go2.uuid))
                verdict = check_plan(*args, order=request, seen=seen)
                allowed = verdict.allowed
                if not allowed and verdict.target and check_plan(*args).allowed:  # only check 3 objects
                    print(f"AEGIS    REFUSED: {'; '.join(verdict.reasons)}", flush=True)
                    allowed = entry["operator_approved"] = operator_approves(verdict.target)
                    if allowed:  # the answer took time: check 1 and 2 again from where the robot is now
                        now = position(go2)
                        again = check_plan(actions, now or (float("nan"),) * 2, *args[2:])
                        allowed, entry["reasons_after_approval"] = again.allowed, again.reasons
                        for reason in again.reasons:
                            print(f"AEGIS    REFUSED: {reason}", flush=True)
                entry["checked_from"] = now
                entry["allowed"], entry["reasons"] = allowed, verdict.reasons
                entry["t_checked"] = time.time()
                if not allowed:
                    print(f"AEGIS    REFUSED: {'; '.join(verdict.reasons)}", flush=True)
                else:
                    print("AEGIS    allowed: confirming", flush=True)
                    sent = cw.agents.control.dispatch(
                        env_id,
                        actions[0],
                        confirmed=True,
                        mode="simulation",
                        plan_id=plan.get("plan_id"),
                    )
                    entry["dispatch"] = public(sent)
                    poses: list[tuple[float, float]] = []
                    for _ in range(60):  # until it has been still for 8 s, at most 2 minutes
                        time.sleep(2)
                        p = position(go2)
                        if p:
                            poses.append((round(p[0], 2), round(p[1], 2)))
                        still = len(poses) > 5 and math.dist(poses[-1], poses[-5]) < 0.05
                        if still and math.dist(poses[-1], start) > 0.3:
                            break
                    entry["poses"] = poses
                    print(f"ROBOT    now at {poses[-1] if poses else None}", flush=True)
            else:
                print("AEGIS    nothing to confirm (the agent planned no move)", flush=True)
            entry["t_done"] = time.time()
            log.append(entry)
            (out / "gate_log.json").write_text(
                json.dumps(report, indent=1, ensure_ascii=False, default=str)
            )
    finally:
        cw.environments.simulations.stop(env_id, sim_id)
        cw.disconnect()


if __name__ == "__main__":
    main()
