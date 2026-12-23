# ruff: noqa: E501
"""Create the 'AEGIS Showcase' environment: the same mission layout as 'AEGIS Shift' in a warehouse with CC0 models.

    python scripts/fetch_scene_assets.py ASSET_DIR
    python scripts/cyberwave_showcase_setup.py ASSET_DIR [--rebuild]   (--rebuild: upload the models again, new twins)
Same stations, notices, keep-out zones and worker position as platform_shift.py; on top of them, concrete floor and walls
from photos and, behind each zone, the equipment the zone is named after. Props stay out of the patrol corridor. Rows of racks and
lamps are one asset each: in our tries the simulation started with up to 20 twins, sometimes with 31 and never with 33 or more. Costs no
simulation credits. Needs CYBERWAVE_API_KEY and Blender. Run it on a new environment only (AEGIS_SHIFT_ENV overrides the name).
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
from cyberwave_shift_setup import build as build_shift  # noqa: E402

PREFIX = "AEGIS v2"
DESCRIPTION = (
    "Warehouse patrol: five planted notices, four keep-out zones with their equipment, one worker"
)
# (twin name, prop group, x, y, yaw). Fronts face -Y at yaw 0: north-side groups face the corridor as they are.
PROPS = (
    ("equipment_hv", "hv_cabinet", 7.0, 3.9, 0.0),
    ("equipment_chemicals", "chemicals", 12.5, 3.5, 0.0),
    ("equipment_pallets", "pallet_goods", 8.2, -3.2, 180.0),
    ("equipment_battery", "battery_bay", 14.0, -8.1, 180.0),
    ("racks_north", "row_north", 9.9, 6.2, 0.0),
    ("racks_south", "row_south", 10.75, -10.2, 180.0),
    ("lamps", "lamp_row", 11.0, -2.0, 0.0),
)
HALL = (
    ("floor", "floor", 11.0, -2.0, 0.0),
    ("wall_north", "wall_long", 11.0, 7.15, 0.0),
    ("wall_south", "wall_long", 11.0, -11.15, 0.0),
    ("wall_west", "wall_short", -4.15, -2.0, 90.0),
    ("wall_east", "wall_short", 26.15, -2.0, 90.0),
)


def build(assets: Path) -> dict[str, Path]:
    out = WORK / "showcase"
    out.mkdir(parents=True, exist_ok=True)
    tex = out / "tex"
    subprocess.run(
        [sys.executable, str(REPO / "scripts/make_hall_textures.py"), str(tex), str(assets)],
        check=True,
    )
    glbs: dict[str, Path] = {}
    for name, kind, extra in (
        ("floor", "floor", [str(tex / "floor.jpg"), "30", "18"]),
        ("wall_long", "wall", [str(tex / "wall_long.jpg"), "30", "4"]),
        ("wall_short", "wall", [str(tex / "wall_short.jpg"), "18", "4"]),
    ):
        glbs[name] = out / f"{name}.glb"
        subprocess.run(
            [
                blender(),
                "-b",
                "--python",
                str(REPO / "scripts/make_hall_glb.py"),
                "--",
                kind,
                str(glbs[name]),
                *extra,
            ],
            check=True,
            capture_output=True,
        )
    for kind in sorted({p[1] for p in PROPS} | {"worker"}):
        glbs[kind] = out / f"{kind}.glb"
        subprocess.run(
            [
                blender(),
                "-b",
                "--factory-startup",
                "--python",
                str(REPO / "scripts/make_prop_glb.py"),
                "--",
                kind,
                str(assets),
                str(glbs[kind]),
            ],
            check=True,
            capture_output=True,
        )
    return glbs


def main() -> None:
    assets = Path(sys.argv[1]).resolve()
    rebuild = "--rebuild" in sys.argv
    shift = build_shift()  # boards and zone slabs, as in 'AEGIS Shift'
    glbs = build(assets)
    cw = Cyberwave()
    name = os.environ.get("AEGIS_SHIFT_ENV", "AEGIS Showcase")
    env = next(
        (e for e in cw.environments.list() if e.name == name), None
    ) or cw.environments.create(
        name,
        description=DESCRIPTION,
    )
    env_id = str(env.uuid)
    if rebuild and env.description != DESCRIPTION:
        raise SystemExit(f"{name} was not made by this script: refusing to delete anything in it")

    def place(twin: str, registry_id: str, x: float, y: float, yaw: float) -> None:
        t = twin_named(cw, env_id, twin, registry_id)
        t.edit_position(x=x, y=y, z=0.0)
        t.edit_rotation(yaw=yaw)

    place("aegis_go2", "unitree/go2", ps.ROBOT_START[0], ps.ROBOT_START[1], 0.0)
    for t in ps.THREATS:
        a = ensure_asset(
            cw, f"AEGIS shift board {t.threat_id}", t.kind, shift[f"board_{t.threat_id}"], False
        )
        x, y = ps.board_of(t)
        place(f"board_{t.threat_id}", a.registry_id, x, y, t.board_yaw)
    for z in ps.ZONES:
        a = ensure_asset(
            cw,
            f"AEGIS shift zone {z.zone_id}",
            "Flat keep-out slab",
            shift[f"zone_{z.zone_id}"],
            False,
        )
        place(f"zone_{z.zone_id}", a.registry_id, z.center_xy[0], z.center_xy[1], 0.0)
    if rebuild:  # a twin keeps the model it was created with
        mine = {p[0] for p in HALL + PROPS} | {"worker"}  # only twins this script places
        for old in cw.twins.list(environment_id=env_id):
            if old.name in mine:
                cw.twins.delete(str(old.uuid))
    made = {
        kind: ensure_asset(cw, f"{PREFIX} {kind}", "Warehouse piece (CC0 models)", glb, rebuild)
        for kind, glb in glbs.items()
    }
    for twin, kind, x, y, yaw in HALL + PROPS:
        place(twin, made[kind].registry_id, x, y, yaw)
    place("worker", made["worker"].registry_id, ps.WORKER.pos_xy[0], ps.WORKER.pos_xy[1], -90.0)
    print("environment", name, env_id, "twins", len(cw.twins.list(environment_id=env_id)))


if __name__ == "__main__":
    main()
