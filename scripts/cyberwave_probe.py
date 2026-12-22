"""One-shot live probe of Cyberwave simulation control (single attempt, hard caps).

Question answered: in a MuJoCo cloud simulation, which commands move the Go2, can we read the Go2
and a human twin's position back from the platform, and does the dynamic shield run on that state?
Cost: ~0.01 credits/minute (SDK rate table); capped at 300 s and 3.0 credits. Everything raw is
written to the evidence file; failures are recorded verbatim, never retried.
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
from go2_chaos_arena.cyberwave_runtime import CyberwaveShieldRuntime, parse_position
from go2_chaos_arena.cyberwave_scene import _create_or_get_twin, load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]

OUT = Path(sys.argv[1])
BACKEND = sys.argv[2] if len(sys.argv) > 2 else "simulation"  # "simulation" (MuJoCo) or "isaac"
MAX_SIM_SECONDS = float(sys.argv[3]) if len(sys.argv) > 3 else 180.0
CREDIT_CAP = float(sys.argv[4]) if len(sys.argv) > 4 else 3.0
NO_G1 = len(sys.argv) > 5 and sys.argv[5] == "no_g1"  # Isaac rejects the G1 twin
RATE_PER_MIN = {"simulation": 0.01, "isaac": 0.05}[BACKEND]  # SDK rate table
BUDGET = CreditBudgetGuard(max_credits=CREDIT_CAP)
report: dict = {
    "started_utc": datetime.now(UTC).isoformat(),
    "max_sim_seconds": MAX_SIM_SECONDS,
    "credit_cap": CREDIT_CAP,
    "backend": BACKEND,
    "steps": {},
    "errors": {},
}
lock = threading.Lock()
raw: list[dict] = []


def rec(name: str, fn):
    """Run one probe step, store result or the exact exception, never raise."""
    try:
        report["steps"][name] = fn()
    except Exception as exc:  # noqa: BLE001 - the probe's job is to record failures
        report["errors"][name] = {
            "type": type(exc).__name__,
            "msg": str(exc)[:400],
            "tb": traceback.format_exc()[-600:],
        }


def listener(tag):
    def cb(msg):
        with lock:
            raw.append({"t": time.time(), "tag": tag, "msg": msg})

    return cb


from cyberwave import Cyberwave  # noqa: E402

load_dotenv(REPO_ROOT / ".env")
t_start = time.time()
cw = Cyberwave()
sim = None
env_id = None
try:
    env_id = cw._resolve_environment_id(cw.config.environment_id)
    report["environment_id"] = env_id
    BUDGET.authorize(RATE_PER_MIN * MAX_SIM_SECONDS / 60.0, "probe_session_capped_duration")
    go2 = _create_or_get_twin(cw, "unitree/go2", env_id, "inspector_go2")
    g1 = (
        None
        if NO_G1
        else _create_or_get_twin(cw, "unitree/unitree-g1", env_id, "human_operator_g1")
    )
    report["twins"] = {
        "go2": str(go2.uuid),
        "g1": None if g1 is None else str(g1.uuid),
        "go2_class": type(go2).__name__,
    }
    go2.edit_position(x=-1.65, y=-0.25, z=0.285)
    if g1 is not None:
        g1.edit_position(x=1.0, y=-0.25, z=0.0)

    if BACKEND == "isaac":
        # Editing twins creates a new environment revision: rebuild the scene bundle for it first.
        sims_api = cw.environments.simulations
        report["bundle_request"] = str(sims_api.request_scene_bundle(env_id))
        pf = None
        for _ in range(60):
            time.sleep(4)
            pf = sims_api.preflight(env_id, backend="isaac")
            if (pf.get("bundle") or {}).get("status") in ("ready", "failed"):
                break
        report["preflight_before_start"] = {
            k: (pf or {}).get(k) for k in ("enabled", "eligible", "reasons", "blocking_assets")
        } | {"bundle_status": ((pf or {}).get("bundle") or {}).get("status")}
        if (
            not (pf or {}).get("eligible")
            or ((pf or {}).get("bundle") or {}).get("status") != "ready"
        ):
            raise RuntimeError("Isaac preflight not eligible/ready; simulation NOT started")
    sim = cw.affect(BACKEND, environment_id=env_id, duration=MAX_SIM_SECONDS)
    t_sim = time.time()
    report["sim_start_wait_s"] = round(t_sim - t_start, 1)
    cw.mqtt.connect()
    for _ in range(25):
        if getattr(cw.mqtt, "connected", False):
            break
        time.sleep(0.2)
    go2.subscribe_position(listener("go2_pos"))
    if g1 is not None:
        g1.subscribe_position(listener("g1_pos"))
    go2.subscribe_joints(listener("go2_joints"))

    sims = cw.environments.simulations.get_active(env_id)
    report["sim_active"] = {
        "id": str(getattr(sims, "simulation_id", None)),
        "status": getattr(sims, "status", None),
        "backend": getattr(sims, "backend", None),
    }
    time.sleep(3.0)
    report["steps"]["idle_msgs_after_3s"] = len(raw)
    rec("list_movement_names", lambda: [m.get("name") for m in go2.list_movements()])

    def time_left() -> float:
        return MAX_SIM_SECONDS - (time.time() - t_sim)

    def goto_with_retry():
        tries = []
        for k in range(20):
            if time_left() < 110:
                break
            res = str(go2.navigation.goto([-0.65, -0.25, 0.285]))
            tries.append({"try": k, "t_rel": round(time.time() - t_start, 1), "resp": res[:160]})
            if "not ready" not in res.lower():
                break
            time.sleep(5.0)
        return tries

    n0 = len(raw)
    rec("navigation_goto_with_retry", goto_with_retry)
    time.sleep(10.0)
    report["steps"]["msgs_after_goto_10s"] = len(raw) - n0
    n1 = len(raw)
    rec("run_movement_walk_cycle", lambda: str(go2.run_movement("Walk Cycle", source_type="sim")))
    time.sleep(8.0)
    report["steps"]["msgs_after_walk_cycle_8s"] = len(raw) - n1
    n2 = len(raw)

    def g1_edit_during_sim():
        for k in range(1, 6):
            g1.edit_position(x=1.0 - 0.1 * k, y=-0.25, z=0.0)
            time.sleep(0.8)
        return "edited_g1_5_steps_to_x=0.5"

    if g1 is not None:
        rec("g1_edit_position_during_sim", g1_edit_during_sim)
    time.sleep(3.0)
    report["steps"]["msgs_during_g1_edit"] = len(raw) - n2

    def shield_on_real_state():
        rt = CyberwaveShieldRuntime(
            cw,
            go2,
            {} if g1 is None else {"human_operator_g1": g1},
            (),
            budget=CreditBudgetGuard(max_credits=CREDIT_CAP),
            max_state_age_s=30.0,
            allow_no_humans=g1 is None,
        )
        rt.connect(0.0, start_simulation=False)
        for m in list(raw)[-400:]:
            if m["tag"] == "go2_pos":
                rt._on_msg("robot", rt._robot_track, m["msg"])
            elif m["tag"] == "g1_pos":
                rt._on_msg("human_operator_g1", rt._human_tracks["human_operator_g1"], m["msg"])
        scene = rt.snapshot()
        rec_ = rt.step((0.8, -0.25), AuthoritySource.AUTHORIZED_MISSION)
        return {
            "scene_built": scene is not None,
            "robot_xy": scene.robot_xy if scene else None,
            "humans": {h.entity_id: h.pos_xy for h in scene.humans} if scene else None,
            "action": rec_.action,
            "reasons": list(rec_.reasons),
            "sent_target": rec_.sent_target,
        }

    rec("shield_on_platform_state", shield_on_real_state)
except Exception as exc:  # noqa: BLE001
    report["errors"]["fatal"] = {
        "type": type(exc).__name__,
        "msg": str(exc)[:500],
        "tb": traceback.format_exc()[-800:],
    }
finally:
    stopped = "not_started"
    try:
        if env_id:
            active = cw.environments.simulations.get_active(env_id)
            if active is not None:
                try:
                    active.stop()
                    stopped = "stopped"
                except Exception as exc:  # noqa: BLE001
                    from cyberwave.managers.simulations import SimulationManager

                    sid = getattr(active, "simulation_id", None) or getattr(active, "id", None)
                    SimulationManager(cw.api).stop(env_id, str(sid))
                    stopped = f"stopped_via_manager_after:{type(exc).__name__}"
            else:
                stopped = "none_active"
            time.sleep(2.0)
            report["active_after_stop"] = str(cw.environments.simulations.get_active(env_id))
    except Exception as exc:  # noqa: BLE001
        stopped = f"stop_error:{type(exc).__name__}:{str(exc)[:200]}"
    report["stop_status"] = stopped
    report["wall_seconds"] = round(time.time() - t_start, 1)
    report["estimated_credits"] = round(report["wall_seconds"] / 60 * RATE_PER_MIN, 3)
    report["raw_message_count"] = len(raw)
    shapes: dict = {}
    for m in raw:
        shapes.setdefault(m["tag"], m["msg"])
    report["first_message_per_stream"] = shapes
    report["raw_sample"] = raw[:30]
    counts: dict = {}
    series: dict = {"go2_pos": [], "g1_pos": []}
    for m in raw:
        st = (m["msg"].get("source_type") if isinstance(m["msg"], dict) else None) or "?"
        counts[f"{m['tag']}/{st}"] = counts.get(f"{m['tag']}/{st}", 0) + 1
        if m["tag"] in series:
            xy = parse_position(m["msg"])
            z = (m["msg"].get("position") or {}).get("z") if isinstance(m["msg"], dict) else None
            series[m["tag"]].append(
                [
                    round(m["t"] - t_start, 2),
                    st,
                    None if xy is None else [round(xy[0], 3), round(xy[1], 3)],
                    z,
                ]
            )
    report["counts_by_stream_and_source"] = counts
    report["position_series"] = {k: v[:: max(1, len(v) // 60)] for k, v in series.items()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({k: report[k] for k in ("stop_status", "wall_seconds", "raw_message_count")}))
    try:
        cw.disconnect()
    except Exception:  # noqa: BLE001
        pass
