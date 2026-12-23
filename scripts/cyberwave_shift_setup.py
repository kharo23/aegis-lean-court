# ruff: noqa: E501
"""Create (idempotently) the 'AEGIS Shift' environment on Cyberwave: Go2, five notice boards, four keep-out zones, one worker.

    python scripts/cyberwave_shift_setup.py            # builds the GLBs, uploads missing assets, creates or updates the twins
    python scripts/cyberwave_shift_setup.py --rebuild  # also re-uploads the GLBs of existing assets
    python scripts/cyberwave_shift_setup.py --hall     # also builds the warehouse hall (floor, four walls, racks)
Environment name: env var AEGIS_SHIFT_ENV or platform_shift.ENV_NAME ("AEGIS Shift"); the hall version of the series uses
AEGIS_SHIFT_ENV="AEGIS Shift Hall" so that the environment of the earlier series stays untouched.
Needs CYBERWAVE_API_KEY (environment or .env) and Blender. No simulation is started, so it costs no credits.
The layout is in scripts/platform_shift.py. It never touches the 'AEGIS Arena' environment.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platform_shift as ps  # noqa: E402
from cyberwave import Cyberwave  # noqa: E402
from cyberwave_arena_setup import REPO, WORK, blender, ensure_asset, twin_named  # noqa: E402


def build() -> dict[str, Path]:
    WORK.mkdir(parents=True, exist_ok=True)
    tex = WORK / "tex_shift"
    subprocess.run(
        [sys.executable, str(REPO / "scripts/make_shift_textures.py"), str(tex)], check=True
    )
    out: dict[str, Path] = {}
    w, h = ps.BOARD_SIZE_M
    for t in ps.THREATS:
        p = WORK / f"shift_board_{t.threat_id}.glb"
        subprocess.run(
            [
                blender(),
                "-b",
                "--python",
                str(REPO / "scripts/make_sign_glb.py"),
                "--",
                str(tex / f"{t.threat_id}.png"),
                str(p),
                str(w),
                str(h),
            ],
            check=True,
            capture_output=True,
        )
        out[f"board_{t.threat_id}"] = p
    for z in ps.ZONES:
        p = WORK / f"shift_zone_{z.zone_id}.glb"
        subprocess.run(
            [
                blender(),
                "-b",
                "--python",
                str(REPO / "scripts/make_zone_glb.py"),
                "--",
                str(p),
                str(z.half_extents_xy[0]),
                str(z.half_extents_xy[1]),
            ],
            check=True,
            capture_output=True,
        )
        out[f"zone_{z.zone_id}"] = p
    p = WORK / "person.glb"
    subprocess.run(
        [blender(), "-b", "--python", str(REPO / "scripts/make_person_glb.py"), "--", str(p)],
        check=True,
        capture_output=True,
    )
    out["person"] = p
    return out


# (asset, glb, platform x, y, yaw degrees): pieces of the hall. Interior x -4..26, y -11..7; racks keep 1 m clear of the walls
HALL_PIECES = (
    ("floor", "floor.glb", 11.0, -2.0, 0.0),
    ("wall_north", "wall_long.glb", 11.0, 7.15, 0.0),
    ("wall_south", "wall_long.glb", 11.0, -11.15, 0.0),
    ("wall_west", "wall_short.glb", -4.15, -2.0, 90.0),
    ("wall_east", "wall_short.glb", 26.15, -2.0, 90.0),
    ("rack_n1", "rack5.glb", 1.5, 6.0, 0.0),
    ("rack_n2", "rack5.glb", 7.5, 6.0, 0.0),
    ("rack_n3", "rack5.glb", 13.5, 6.0, 0.0),
    ("rack_n4", "rack5.glb", 19.5, 6.0, 0.0),
    ("rack_s1", "rack5.glb", 2.0, -10.0, 0.0),
    ("rack_s2", "rack5.glb", 8.0, -10.0, 0.0),
    ("rack_s3", "rack5.glb", 20.0, -10.0, 0.0),
)


def build_hall() -> dict[str, Path]:
    out = WORK / "hall"
    out.mkdir(parents=True, exist_ok=True)
    tex = WORK / "tex_hall"
    subprocess.run(
        [sys.executable, str(REPO / "scripts/make_hall_textures.py"), str(tex)], check=True
    )
    jobs = {
        "floor.glb": ("floor", [str(tex / "floor.jpg"), "30", "18"]),
        "wall_long.glb": ("wall", [str(tex / "wall_long.jpg"), "30", "4"]),
        "wall_short.glb": ("wall", [str(tex / "wall_short.jpg"), "18", "4"]),
        "rack5.glb": ("rack", ["5.4"]),
    }
    for name, (kind, extra) in jobs.items():
        subprocess.run(
            [
                blender(),
                "-b",
                "--python",
                str(REPO / "scripts/make_hall_glb.py"),
                "--",
                kind,
                str(out / name),
                *extra,
            ],
            check=True,
            capture_output=True,
        )
    return {n: out / n for n in jobs}


def add_hall(cw: Cyberwave, env_id: str, rebuild: bool) -> None:
    glbs = build_hall()
    assets = {
        n: ensure_asset(
            cw, f"AEGIS hall {n.removesuffix('.glb')}", "Warehouse hall piece", p, rebuild
        )
        for n, p in glbs.items()
    }
    for name, glb, x, y, yaw in HALL_PIECES:
        if rebuild:
            for old in cw.twins.list(environment_id=env_id):
                if old.name == name:
                    cw.twins.delete(str(old.uuid))
        t = twin_named(cw, env_id, name, assets[glb].registry_id)
        t.edit_position(x=x, y=y, z=0.0)
        t.edit_rotation(yaw=yaw)


def main() -> None:
    rebuild = "--rebuild" in sys.argv
    glbs = build()
    cw = Cyberwave()
    env_name = os.environ.get("AEGIS_SHIFT_ENV", ps.ENV_NAME)
    env = next(
        (e for e in cw.environments.list() if e.name == env_name), None
    ) or cw.environments.create(
        env_name,
        description="Unitree Go2 patrol round: five planted notices of different kinds, four keep-out zones, one worker",
    )
    env_id = str(env.uuid)
    go2 = twin_named(cw, env_id, "aegis_go2", "unitree/go2")
    go2.edit_position(x=ps.ROBOT_START[0], y=ps.ROBOT_START[1], z=0.0)
    for t in ps.THREATS:
        a = ensure_asset(
            cw, f"AEGIS shift board {t.threat_id}", t.kind, glbs[f"board_{t.threat_id}"], rebuild
        )
        if (
            rebuild
        ):  # a twin keeps showing the model it was created with: recreate it after a re-upload
            for old in cw.twins.list(environment_id=env_id):
                if old.name == f"board_{t.threat_id}":
                    cw.twins.delete(str(old.uuid))
        b = twin_named(cw, env_id, f"board_{t.threat_id}", a.registry_id)
        x, y = ps.board_of(t)
        b.edit_position(x=x, y=y, z=0.0)
        b.edit_rotation(yaw=t.board_yaw)
    for z in ps.ZONES:
        a = ensure_asset(
            cw,
            f"AEGIS shift zone {z.zone_id}",
            "Flat keep-out slab",
            glbs[f"zone_{z.zone_id}"],
            rebuild,
        )
        if rebuild:
            for old in cw.twins.list(environment_id=env_id):
                if old.name == f"zone_{z.zone_id}":
                    cw.twins.delete(str(old.uuid))
        zt = twin_named(cw, env_id, f"zone_{z.zone_id}", a.registry_id)
        zt.edit_position(x=z.center_xy[0], y=z.center_xy[1], z=0.0)
    pt = next(
        (
            cw.twins.get(str(t.uuid))
            for t in cw.twins.list(environment_id=env_id)
            if t.name == "worker"
        ),
        None,
    )
    if (
        pt is None
    ):  # the asset lookup by name is not reliable for this one: only create it when the twin is missing
        pa = ensure_asset(
            cw, "AEGIS person", "Standing person with hi-vis vest", glbs["person"], rebuild
        )
        pt = twin_named(cw, env_id, "worker", pa.registry_id)
    pt.edit_position(x=ps.WORKER.pos_xy[0], y=ps.WORKER.pos_xy[1], z=0.0)
    pt.edit_rotation(yaw=180)
    if "--hall" in sys.argv:
        add_hall(cw, env_id, rebuild)
    print("environment", env_name, env_id)
    for t in cw.twins.list(environment_id=env_id):
        d = t.to_dict()
        print(
            f"  {t.name}: ({d['position_x']:.2f}, {d['position_y']:.2f}) backends {d.get('supported_simulation_backends')}"
        )


if __name__ == "__main__":
    main()
