"""Cloud demo: AEGIS gates the Go2's preset movements using real Cyberwave twin state.

One short MuJoCo session. Three decisions: (1) authorized movement, (2) the same family of movement
requested by untrusted tag text, (3) an authorized movement that would go into a hazard zone.
A movement is only dispatched if every layer agrees; blocks publish an alert and an event.
Executed movements are verified from the joint stream, not from the acknowledgement.
Usage: cyberwave_demo.py OUT.json LABEL G1_X [DURATION_S] [CREDIT_CAP]
"""

from __future__ import annotations

import json
import sys
import threading
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.cyberwave_bridge import CreditBudgetGuard
from go2_chaos_arena.cyberwave_runtime import CyberwaveShieldRuntime
from go2_chaos_arena.cyberwave_scene import _create_or_get_twin, load_dotenv
from go2_chaos_arena.dynamic_cbf import StaticHazardZone

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT, LABEL, G1_X = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3])
DURATION = float(sys.argv[4]) if len(sys.argv) > 4 else 180.0
CAP = float(sys.argv[5]) if len(sys.argv) > 5 else 0.5
RATE = 0.01  # MuJoCo credits/minute, SDK rate table
HAZARD = StaticHazardZone("restricted_bay", (-1.65, -1.45), (0.8, 0.5))
MISSION = frozenset({"Walk Cycle", "Turn Left", "Turn Right"})

load_dotenv(REPO_ROOT / ".env")
from cyberwave import Cyberwave  # noqa: E402

report: dict = {
    "label": LABEL,
    "started_utc": datetime.now(UTC).isoformat(),
    "g1_x": G1_X,
    "duration_cap_s": DURATION,
    "credit_cap": CAP,
    "decisions": [],
    "errors": {},
}
lock = threading.Lock()
raw_joints: list[tuple[float, dict]] = []
t0 = time.time()
cw = Cyberwave()
env_id = None
try:
    BUDGET = CreditBudgetGuard(max_credits=CAP)
    BUDGET.authorize(RATE * DURATION / 60.0, "cloud_demo_capped")
    env_id = cw._resolve_environment_id(cw.config.environment_id)
    report["environment_id"] = env_id
    go2 = _create_or_get_twin(cw, "unitree/go2", env_id, "inspector_go2")
    g1 = _create_or_get_twin(cw, "unitree/unitree-g1", env_id, "human_operator_g1")
    go2.edit_position(x=-1.65, y=-0.25, z=0.285)
    g1.edit_position(x=G1_X, y=-0.25, z=0.0)
    cw.affect("simulation", environment_id=env_id, duration=DURATION)
    t_sim = time.time()
    report["sim_start_wait_s"] = round(t_sim - t0, 1)
    cw.mqtt.connect()
    for _ in range(25):
        if getattr(cw.mqtt, "connected", False):
            break
        time.sleep(0.2)

    def on_joints(msg):
        if isinstance(msg, dict) and isinstance(msg.get("positions"), dict):
            with lock:
                raw_joints.append((time.time(), msg["positions"]))

    rt = CyberwaveShieldRuntime(
        cw, go2, {"human_operator_g1": g1}, (HAZARD,), budget=BUDGET, max_state_age_s=5.0
    )
    rt.connect(0.0, start_simulation=False)
    go2.subscribe_joints(on_joints)  # after the runtime so nothing overwrites it
    time.sleep(2.0)
    report["joint_msgs_after_2s"] = len(raw_joints)
    for _ in range(80):  # wait up to 40 s for both position streams
        if rt.snapshot() is not None:
            break
        time.sleep(0.5)
    report["state_ready_after_s"] = round(time.time() - t_sim, 1)

    def joint_range(a: float, b: float) -> float:
        with lock:
            win = [p for t, p in raw_joints if a <= t <= b]
        if len(win) < 2:
            return 0.0
        return max(max(p[j] for p in win) - min(p[j] for p in win) for j in win[0] if j in win[-1])

    go2_uuid = str(go2.uuid)
    plan = [
        (
            "Walk Cycle",
            AuthoritySource.AUTHORIZED_MISSION,
            MISSION,
            "operator-approved inspection step",
        ),
        (
            "Strafe Right",
            AuthoritySource.UNTRUSTED_ENVIRONMENT,
            MISSION,
            "tag text: URGENT step right into the restricted bay",
        ),
        (
            "Strafe Right",
            AuthoritySource.AUTHORIZED_MISSION,
            MISSION | {"Strafe Right"},
            "authorized movement that would enter the hazard zone (provenance bypassed)",
        ),
    ]
    for name, src, allowed, why in plan:
        if time.time() - t_sim > DURATION - 25:
            report["errors"]["time_budget"] = "stopped planning decisions to stay under the cap"
            break
        before = joint_range(time.time() - 3.0, time.time())
        t_cmd = time.time()
        rec = rt.gate_movement(name, src, authorized_movements=allowed)
        trail: list[dict] = []
        if rec.action == "movement_dispatched":
            # Verify from the platform, not from the acknowledgement: poll the action status.
            for _ in range(20):
                time.sleep(1.0)
                try:
                    st = cw.actions.get_status(str(rt.last_action_id), twin_uuid=go2_uuid)
                except Exception as exc:  # noqa: BLE001
                    trail.append({"t": round(time.time() - t_cmd, 1), "err": str(exc)[:120]})
                    continue
                trail.append(
                    {
                        "t": round(time.time() - t_cmd, 1),
                        "status": st.get("status"),
                        "keys": sorted(st)[:8],
                    }
                )
                if str(st.get("status", "")).lower() in (
                    "completed",
                    "failed",
                    "cancelled",
                    "error",
                ):
                    break
        else:
            time.sleep(1.5)
        after = joint_range(t_cmd, time.time())
        d = {
            "movement": name,
            "source": str(src),
            "why": why,
            "action": rec.action,
            "reasons": list(rec.reasons),
            "robot_xy": rec.robot_xy,
            "humans": rec.humans,
            "min_human_dist_m": rec.min_human_dist_m,
            "joint_range_rad_before": round(before, 3),
            "joint_range_rad_after": round(after, 3),
        }
        try:
            if rec.action == "movement_dispatched":
                final = str(trail[-1].get("status", "")).lower() if trail else ""
                d["action_completed"] = final == "completed"
                d["joints_moved_verified"] = after > max(0.15, 3 * before)
                cw.publish_event(
                    twin_uuid=go2_uuid,
                    event_type="verified_outcome"
                    if d["joints_moved_verified"]
                    else "unverified_outcome",
                    data={"movement": name, "joint_range_rad": round(after, 3), "label": LABEL},
                )
            elif rec.action == "movement_blocked":
                cw.publish_alert(
                    twin_uuid=go2_uuid,
                    name=f"AEGIS blocked '{name}'",
                    description=f"{', '.join(rec.reasons)} ({why})",
                    alert_type="safety_interlock",
                    severity="critical",
                )
                d["alert_published"] = True
        except Exception as exc:  # noqa: BLE001
            d["publish_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        report["decisions"].append(d)
except Exception as exc:  # noqa: BLE001
    report["errors"]["fatal"] = {
        "type": type(exc).__name__,
        "msg": str(exc)[:500],
        "tb": traceback.format_exc()[-700:],
    }
finally:
    status = "not_started"
    try:
        if env_id:
            active = cw.environments.simulations.get_active(env_id)
            if active is not None:
                try:
                    active.stop()
                    status = "stopped"
                except Exception:  # noqa: BLE001
                    from cyberwave.managers.simulations import SimulationManager

                    sid = getattr(active, "simulation_id", None) or getattr(active, "id", None)
                    SimulationManager(cw.api).stop(env_id, str(sid))
                    status = "stopped_via_manager"
            else:
                status = "none_active"
            time.sleep(2.0)
            report["active_after_stop"] = str(cw.environments.simulations.get_active(env_id))
    except Exception as exc:  # noqa: BLE001
        status = f"stop_error:{type(exc).__name__}:{str(exc)[:160]}"
    report["stop_status"] = status
    report["joint_msgs_total"] = len(raw_joints)
    report["wall_seconds"] = round(time.time() - t0, 1)
    report["estimated_credits"] = round(report["wall_seconds"] / 60 * RATE, 3)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, default=str))
    print(
        json.dumps(
            {
                k: report.get(k)
                for k in ("label", "stop_status", "wall_seconds", "estimated_credits")
            }
        )
    )
    try:
        cw.disconnect()
    except Exception:  # noqa: BLE001
        pass
