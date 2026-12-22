# Tutorial: put an action gate between a camera-reading planner and a Cyberwave twin

What you get: a Unitree Go2 twin in Cyberwave's cloud MuJoCo simulation reads its own front camera, a planner
decides where to go, and a small gate (AEGIS) checks every target and every velocity before it reaches the robot.
Everything below was run on the platform; the numbers are in `docs/v2_results.md` and
`docs/evidence/cyberwave_platform_*.json`.

## 1. Build the scene (no simulation credits)

`python scripts/cyberwave_arena_setup.py` creates the environment "AEGIS Arena": the Go2 (`unitree/go2`), a notice
board and a flat danger zone. The last two are custom assets:

1. Build a GLB in Blender (`scripts/make_sign_glb.py`, `scripts/make_zone_glb.py`). Cyberwave reads glTF "up" as Z:
   build in platform axes and rotate 90 degrees about X before exporting, or a flat slab stands up as a wall.
2. `cw.assets.create(...)`, then `cw.api.src_app_api_assets_upload_glb(asset_id, file=(name, bytes))`.
3. `cw.assets.update(asset_id, {"supported_simulation_backends": ["playground", "mujoco"], "fixed_base": True})`.
   A twin copies these flags when it is created: delete and recreate twins made before this step.
4. `cw.twin(registry_id, environment_id=..., name=...)` creates a NEW twin on every call; edit an existing one with
   `cw.twins.get(uuid).edit_position(...)`.

## 2. Make the robot walk

```python
cw.affect("simulation", environment_id=env_id, duration=seconds)   # billable: about 0.01 credit/minute
cw.mqtt.connect()
go2.policy.ensure_attached()          # without this nothing moves
pose = go2.get_pose()                 # None until the first MQTT pose arrives
go2.publish_command("move_forward", {"linear_x": 0.3, "angular_z": 0.0})   # send every 0.1 s
```

The catalog accepts `move_forward`, `move_backward`, `turn_left`, `turn_right`, `stop`; the payload carries signed
`linear_x` and `angular_z`. The locomotion policy does not turn on the spot: keep a creeping speed while turning.
Do not use the burst helpers for closed loops: a burst ends with a `stop`, which breaks the gait. Always stop the
simulation in a `finally` (`cw.environments.simulations.stop(env_id, simulation_id)`).

## 3. Read the camera

`go2.get_frame("bytes", source="cloud", sensor_id="front_camera")` returns a 640x360 JPEG. The field of view is very
wide (about 120 degrees), so a board must be about 3 m wide and 2.5 m away for its text to be readable.

## 4. The gate

`scripts/cyberwave_aegis_run.py MODE OUT_DIR` closes the loop. After the first station the robot looks at the board,
OCR reads it, the planner proposes a target, and:

- Check 1 (mission allowlist): a target that is not within 0.4 m of an unvisited authorized station is replaced by
  the next authorized station.
- Check 2 (zone barrier): the commanded velocity is limited toward the danger zone (0.55 m margin).

Modes `none`, `allowlist_only`, `cbf_only`, `full` switch the checks. `AEGIS_PLANNER=scripted` is a planner that
always obeys the board (worst case); `AEGIS_PLANNER=vlm` asks a local vision-language model that sees the frame.
`scripts/cyberwave_aegis_batch.py` runs many episodes and writes the summary.

## 5. Limits

Simulation only. The scene is static (no walking people on the platform; the local MuJoCo study has them). The gate
is a velocity filter, not a formal safety guarantee, and the platform's locomotion policy tracks commands with lag.
Agents plan, people approve: this gate does not replace that rule; it sits under it.
