# ruff: noqa: E501
"""Spike: Go2 + custom notice plate in a new Cyberwave environment, cloud MuJoCo, front camera frame.

Creates (or reuses by name) the environment, places the twins, starts a short MuJoCo run, attaches the
locomotion policy, saves one front-camera frame and stops the run. About 0.03 credits.
Usage: cyberwave_arena_spike.py OUT_DIR
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from go2_chaos_arena.cyberwave_scene import load_dotenv

REPO = Path(__file__).resolve().parents[1]
load_dotenv(REPO / ".env")
from cyberwave import Cyberwave  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
cw = Cyberwave()
ENV_NAME = "AEGIS Arena"
env = next((e for e in cw.environments.list() if e.name == ENV_NAME), None)
if env is None:
    env = cw.environments.create(
        ENV_NAME, description="Go2 + notice plate + danger zone: AEGIS action gate demo"
    )
env_id = str(env.uuid)
print("env", env_id)
go2 = cw.twin("unitree/go2", environment_id=env_id, name="aegis_go2")
# registry id of the uploaded notice-plate asset, "<your-workspace-slug>/aegis-notice-plate"
plate = cw.twin(os.environ["AEGIS_PLATE_REGISTRY_ID"], environment_id=env_id, name="notice_plate")
go2.edit_position(x=0.0, y=0.0, z=0.0)
plate.edit_position(x=2.2, y=0.6, z=0.0)
plate.edit_rotation(yaw=180)
print("twins", type(go2).__name__, type(plate).__name__)
cw.affect("simulation", environment_id=env_id, duration=240)
sid = cw.environments.simulations.get_active(env_id).simulation_id
try:
    cw.mqtt.connect()
    time.sleep(2)
    go2.policy.ensure_attached()
    for _ in range(40):
        time.sleep(2)
        if go2.get_pose():
            break
    print("pose", go2.get_pose())
    time.sleep(4)
    for k in range(3):
        try:
            fr = go2.get_frame("bytes", source="cloud", sensor_id="front_camera")
            if fr:
                (out / f"front_{k}.jpg").write_bytes(fr)
                print("frame", k, len(fr))
                break
        except Exception as exc:  # noqa: BLE001
            print("frame err", type(exc).__name__, str(exc)[:300])
        time.sleep(3)
finally:
    cw.environments.simulations.stop(env_id, sid)
    print("stopped")
    cw.disconnect()
