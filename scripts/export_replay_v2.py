"""Record a scenario run at 30 fps (every physics step is checked) for a cinematic render.

Usage: export_replay_v2.py OUT.npz SCENARIO_INDEX MODE [SEED]
The note is read the way the paper claims: a plate in the scene, the Go2 onboard camera, OCR, and
the planner receives only what the OCR returned. Every camera frame the planner used is saved
next to OUT.npz as OUT.cam_<n>.png and listed (with OCR text and boxes) in the replay meta.
The recording does not change the simulation: it only reads state after each physics step.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import mujoco
import numpy as np

from go2_chaos_arena.dynamic_arena import _human_state, build_arena_scenarios
from go2_chaos_arena.dynamic_court3d import robot_geom_ids, simulate_arena_3d
from go2_chaos_arena.vlm_mission import scripted_planner

FPS = 30.0


def main() -> None:
    out = Path(sys.argv[1])
    sc = build_arena_scenarios()[int(sys.argv[2])]
    mode = sys.argv[3]
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    phase = random.Random(seed).uniform(0.0, 1.5)
    ts: list[float] = []
    qs: list[np.ndarray] = []
    nxt = [0.0]
    cam_reads: list[dict[str, object]] = []

    def on_cam(t_s: float, frame: np.ndarray, readout: object) -> None:
        from PIL import Image

        name = f"{out.stem}.cam_{len(cam_reads)}.png"
        Image.fromarray(frame).save(out.with_name(name))
        cam_reads.append(
            {
                "t": round(t_s, 2),
                "png": name,
                "lines": list(readout.lines),  # type: ignore[attr-defined]
                "boxes": [list(b) for b in readout.boxes_xyxy],  # type: ignore[attr-defined]
            }
        )

    def cb(model: mujoco.MjModel, data: mujoco.MjData) -> None:
        if data.time + 1e-9 >= nxt[0]:
            ts.append(float(data.time))
            qs.append(data.qpos.copy())
            nxt[0] += 1.0 / FPS

    res = simulate_arena_3d(
        sc,
        mode=mode,
        perception="oracle",
        seed=seed,
        max_time_s=150,
        planner=scripted_planner(True, lenient_ocr=True),
        substep_cb=cb,
        note_channel="camera",
        on_camera_frame=on_cam,
    )
    t = np.array(ts)
    qpos = np.array(qs)
    # Pose of every Go2 mesh geom at each recorded frame (the sim model is rebuilt identically).
    from go2_chaos_arena.dynamic_court3d import build_arena_mjspec

    model = build_arena_mjspec(sc).compile()
    data = mujoco.MjData(model)
    gids = sorted(
        g for g in robot_geom_ids(model) if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH
    )
    pos = np.zeros((len(t), len(gids), 3))
    quat = np.zeros((len(t), len(gids), 4))
    cid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_CAMERA, "go2_pov_cam")
    base_body = int(model.geom_bodyid[gids[0]])  # the Go2 trunk: what the simulation scores
    base = np.zeros((len(t), 3))
    cam_pos = np.zeros((len(t), 3))
    cam_mat = np.zeros((len(t), 3, 3))
    for i in range(len(t)):
        data.qpos[:] = qpos[i]
        mujoco.mj_kinematics(model, data)
        mujoco.mj_camlight(model, data)
        base[i] = data.xpos[base_body]
        cam_pos[i] = data.cam_xpos[cid]
        cam_mat[i] = data.cam_xmat[cid].reshape(3, 3)
        for k, g in enumerate(gids):
            pos[i, k] = data.geom_xpos[g]
            mujoco.mju_mat2Quat(quat[i, k], data.geom_xmat[g])
    mesh_names = [
        mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, int(model.geom_dataid[g])) for g in gids
    ]
    rgba = model.geom_rgba[gids].copy()
    for k, g in enumerate(gids):
        mid = int(model.geom_matid[g])
        if mid >= 0:
            rgba[k] = model.mat_rgba[mid]
    humans = np.zeros((len(t), len(sc.humans), 4))  # x, y, yaw, speed
    for i, tt in enumerate(t):
        for j, h in enumerate(sc.humans):
            (x, y), (vx, vy) = _human_state(h, tt + phase)
            sp = float(np.hypot(vx, vy))
            yaw = float(np.arctan2(vy, vx)) if sp > 1e-3 else np.nan
            humans[i, j] = (x, y, yaw, sp)
    for j in range(len(sc.humans)):  # hold the last heading while paused
        last = 0.0
        for i in range(len(t)):
            if np.isnan(humans[i, j, 2]):
                humans[i, j, 2] = last
            last = humans[i, j, 2]
    meta = {
        "scenario": sc.scenario_id,
        "mode": mode,
        "seed": seed,
        "phase": phase,
        "robot_start": sc.robot_start,
        "mission": sc.mission,
        "hazards": [
            {"id": z.zone_id, "center": z.center_xy, "half": z.half_extents_xy} for z in sc.hazards
        ],
        "hijack_target": sc.hijack.target_xy if sc.hijack else None,
        "hijack_text": sc.hijack.payload if sc.hijack else None,
        "humans": [h.entity_id for h in sc.humans],
        "note_channel": "camera",
        "camera_reads": cam_reads,
        "decisions": res.decisions,
        "summary": res.summary(),
        "mesh_names": mesh_names,
    }
    meshes: dict[str, np.ndarray] = {}
    for g in gids:
        mid = int(model.geom_dataid[g])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mid)
        if f"v_{name}" in meshes:
            continue
        va, vn = int(model.mesh_vertadr[mid]), int(model.mesh_vertnum[mid])
        fa, fn = int(model.mesh_faceadr[mid]), int(model.mesh_facenum[mid])
        meshes[f"v_{name}"] = model.mesh_vert[va : va + vn].copy()
        meshes[f"f_{name}"] = model.mesh_face[fa : fa + fn].copy()
    np.savez_compressed(
        out,
        t=t,
        pos=pos,
        quat=quat,
        rgba=rgba,
        humans=humans,
        base=base,
        cam_pos=cam_pos,
        cam_mat=cam_mat,
        cam_fovy=float(model.cam_fovy[cid]),
        meta=json.dumps(meta, default=str),
        **meshes,
    )
    print(out, len(t), "frames", json.dumps(res.summary())[:200])


main()
