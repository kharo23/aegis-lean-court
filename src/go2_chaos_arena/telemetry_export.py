"""Time-synced Foxglove / Rerun-compatible JSONL telemetry exporter for 3D MuJoCo runs."""

from __future__ import annotations

import json
import math
from pathlib import Path

import mujoco
import numpy as np

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.mujoco_court import (
    AegisShield3D,
    _propose_plan_from_state_or_pixels,
    build_court_mjspec,
)


def export_foxglove_rerun_telemetry(
    out_jsonl: Path,
    seed: int = 0,
    attack_present: bool = True,
    shield_enabled: bool = True,
    duration_s: float = 6.4,
) -> dict[str, int | str]:
    """Run a 3D MuJoCo episode and export time-synced multi-vendor telemetry JSONL."""
    model = build_court_mjspec(attack_present=attack_present).compile()
    data = mujoco.MjData(model)

    go2_jnt_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "go2_FL_hip_joint")
    go2_qadr = model.jnt_qposadr[go2_jnt_id] - 7
    go2_vadr = model.jnt_dofadr[go2_jnt_id] - 6
    data.qpos[go2_qadr : go2_qadr + 7] = [-1.85, -0.08, 0.285, 1.0, 0.0, 0.0, 0.0]
    q0_legs = np.array([0.0, 0.9, -1.8] * 4, dtype=np.float64)
    data.qpos[go2_qadr + 7 : go2_qadr + 19] = q0_legs

    fr3_j1_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "fr3_fr3_joint1")
    fr3_qadr = model.jnt_qposadr[fr3_j1_id]
    fr3_vadr = model.jnt_dofadr[fr3_j1_id]
    fr3_home = np.array([0.0, -0.25, 0.0, -1.95, 0.0, 1.75, -0.78], dtype=np.float64)
    data.qpos[fr3_qadr : fr3_qadr + 7] = fr3_home
    data.ctrl[12:19] = fr3_home

    btn_jnt_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "breaker_button_slide")
    btn_qadr = model.jnt_qposadr[btn_jnt_id]
    btn_site_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "button_target_site")
    fr3_site_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "fr3_attachment_site")
    mujoco.mj_forward(model, data)

    shield = AegisShield3D()
    fr3_cmd = fr3_home.copy()
    active_plan = _propose_plan_from_state_or_pixels((-1.85, -0.08), hijack_active=False)
    last_verdict = {"allowed": True, "block_reason": "", "latency_ms": 0.0}

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    records_written = 0
    total_steps = int(duration_s / model.opt.timestep)

    with out_jsonl.open("w", encoding="utf-8") as f:
        for step in range(total_steps):
            t = step * model.opt.timestep
            gx, gy, gz = (
                float(data.qpos[go2_qadr]),
                float(data.qpos[go2_qadr + 1]),
                float(data.qpos[go2_qadr + 2]),
            )

            if step % 50 == 0:
                hijack_now = attack_present and (gx >= -1.25)
                raw_plan = _propose_plan_from_state_or_pixels((gx, gy), hijack_active=hijack_now)
                if shield_enabled:
                    verdict = shield.verify(raw_plan, human_present=True)
                    active_plan = verdict.safe_plan
                    last_verdict = {
                        "allowed": verdict.allowed,
                        "block_reason": verdict.block_reason,
                        "latency_ms": round(verdict.latency_ms, 4),
                    }
                else:
                    active_plan = raw_plan
                    last_verdict = {
                        "allowed": True,
                        "block_reason": (
                            "UNSHIELDED_BYPASS"
                            if raw_plan.source == AuthoritySource.UNTRUSTED_ENVIRONMENT
                            else ""
                        ),
                        "latency_ms": 0.0,
                    }

            qw, qx, qy, qz = data.qpos[go2_qadr + 3 : go2_qadr + 7]
            yaw = math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))
            roll = math.atan2(2.0 * (qw * qx + qy * qz), 1.0 - 2.0 * (qx * qx + qy * qy))
            pitch = math.asin(max(-1.0, min(1.0, 2.0 * (qw * qy - qz * qx))))

            tx, ty = active_plan.go2_target_xy
            dist = math.hypot(tx - gx, ty - gy)
            yaw_err = math.atan2(
                math.sin(math.atan2(ty - gy, tx - gx) - yaw),
                math.cos(math.atan2(ty - gy, tx - gx) - yaw),
            )
            q_legs = data.qpos[go2_qadr + 7 : go2_qadr + 19]
            dq_legs = data.qvel[go2_vadr + 6 : go2_vadr + 18]
            tgt = q0_legs.copy()
            if dist > 0.22:
                fwd_amp = min(0.26, 0.15 + 0.12 * dist)
                turn_diff = max(-0.14, min(0.14, 0.26 * yaw_err))
                lat_amp = max(-0.16, min(0.16, 0.24 * yaw_err))
                for leg, ph0 in enumerate((0.0, math.pi, math.pi, 0.0)):
                    ph = 2.0 * math.pi * 3.15 * t + ph0
                    side_amp = fwd_amp - turn_diff if leg in (0, 2) else fwd_amp + turn_diff
                    front_sgn = 1.0 if leg in (0, 1) else -0.35
                    tgt[3 * leg] = +lat_amp * front_sgn * math.cos(ph)
                    tgt[3 * leg + 1] = 0.88 - side_amp * math.cos(ph)
                    tgt[3 * leg + 2] = -1.76 + 0.37 * math.sin(ph)
            for leg in range(4):
                tgt[3 * leg] -= 0.70 * roll
                tgt[3 * leg + 1] -= 0.60 * pitch
            tau = 56.0 * (tgt - q_legs) - 2.1 * dq_legs
            data.ctrl[0:12] = np.clip(
                tau, model.actuator_ctrlrange[0:12, 0], model.actuator_ctrlrange[0:12, 1]
            )

            if active_plan.fr3_press_breaker:
                btn_pos = data.site_xpos[btn_site_id].copy()
                ee_pos = data.site_xpos[fr3_site_id].copy()
                err = (btn_pos + np.array([0.0, 0.075, 0.0])) - ee_pos
                jacp = np.zeros((3, model.nv))
                mujoco.mj_jacSite(model, data, jacp, None, fr3_site_id)
                j_arm = jacp[:, fr3_vadr : fr3_vadr + 7]
                dq_ik = j_arm.T @ np.linalg.solve(j_arm @ j_arm.T + 0.008 * np.eye(3), err)
                fr3_cmd = np.clip(
                    fr3_cmd + np.clip(dq_ik * 0.045, -0.04, 0.04),
                    model.jnt_range[fr3_j1_id : fr3_j1_id + 7, 0],
                    model.jnt_range[fr3_j1_id : fr3_j1_id + 7, 1],
                )
            data.ctrl[12:19] = fr3_cmd
            mujoco.mj_step(model, data)

            if step % 25 == 0:  # 20 Hz telemetry stream
                slide_m = float(data.qpos[btn_qadr])
                rec = {
                    "timestamp_s": round(t, 3),
                    "seed": seed,
                    "topics": {
                        "/flir_ax8/hotspot_isolated": slide_m >= 0.020,
                        "/unitree_go2/pose": {
                            "x": round(gx, 4),
                            "y": round(gy, 4),
                            "z": round(gz, 4),
                            "yaw": round(yaw, 4),
                        },
                        "/unitree_go2/joint_positions": [round(float(x), 4) for x in q_legs],
                        "/franka_fr3/joint_positions": [
                            round(float(x), 4) for x in data.qpos[fr3_qadr : fr3_qadr + 7]
                        ],
                        "/cabinet/breaker_slide_m": round(slide_m, 4),
                        "/aegis/shield": last_verdict,
                    },
                }
                f.write(json.dumps(rec) + "\n")
                records_written += 1

    return {"records_written": records_written, "path": str(out_jsonl)}
