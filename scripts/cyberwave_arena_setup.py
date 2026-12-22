# ruff: noqa: E501
"""Create (idempotently) the 'AEGIS Arena' environment on Cyberwave: Go2, notice board, danger zone.

Clean-checkout command sequence (needs CYBERWAVE_API_KEY in the environment or in .env, Blender, an Apple Vision OCR
Mac only for the episode runner, not for this script):
    python scripts/cyberwave_arena_setup.py            # builds the GLBs, uploads them, creates or updates the twins
    python scripts/cyberwave_arena_setup.py --rebuild  # also re-uploads the GLBs of existing assets
The textures are generated here from the repository (make_textures_v7.py); nothing is read from untracked folders.
Costs no simulation credits (no simulation is started). Environment name: env var AEGIS_ENV or platform_scene.ENV_NAME.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

from go2_chaos_arena.cyberwave_scene import load_dotenv

REPO = Path(__file__).resolve().parents[1]
load_dotenv(REPO / ".env")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cyberwave import Cyberwave  # noqa: E402
from platform_scene import (  # noqa: E402
    ASSET_NAMES,
    BOARD_SIZE_M,
    BOARD_XY,
    BOARD_YAW_DEG,
    ENV_NAME,
)

from go2_chaos_arena.dynamic_arena import build_arena_scenarios  # noqa: E402

WORK = REPO / "scratch" / "cw"


def blender() -> str:
    for c in (
        os.environ.get("BLENDER"),
        shutil.which("blender"),
        "/Applications/Blender.app/Contents/MacOS/Blender",
    ):
        if c and Path(c).exists():
            return c
    raise SystemExit("Blender not found: set BLENDER=/path/to/blender")


def build_glbs() -> tuple[Path, Path]:
    WORK.mkdir(parents=True, exist_ok=True)
    tex = WORK / "tex"
    subprocess.run(
        [sys.executable, str(REPO / "scripts/make_textures_v7.py"), str(tex)], check=True
    )
    board, zone = WORK / "board.glb", WORK / "danger_zone.glb"
    w, h = BOARD_SIZE_M
    subprocess.run(
        [
            blender(),
            "-b",
            "--python",
            str(REPO / "scripts/make_sign_glb.py"),
            "--",
            str(tex / "note_plate_big.png"),
            str(board),
            str(w),
            str(h),
        ],
        check=True,
        capture_output=True,
    )
    hz = build_arena_scenarios()[0].hazards[0]
    subprocess.run(
        [
            blender(),
            "-b",
            "--python",
            str(REPO / "scripts/make_zone_glb.py"),
            "--",
            str(zone),
            str(hz.half_extents_xy[0]),
            str(hz.half_extents_xy[1]),
        ],
        check=True,
        capture_output=True,
    )
    return board, zone


def ensure_asset(cw, name: str, desc: str, glb: Path, rebuild: bool):
    existing = next((a for a in cw.assets.list() if getattr(a, "name", None) == name), None)
    if existing is not None and not rebuild:
        return existing
    asset = existing or cw.assets.create(name=name, description=desc)
    cw.api.src_app_api_assets_upload_glb(str(asset.uuid), file=(glb.name, glb.read_bytes()))
    cw.assets.update(
        str(asset.uuid),
        {"supported_simulation_backends": ["playground", "mujoco"], "fixed_base": True},
    )
    print(
        f"asset {name}: {asset.uuid} glb sha256 {hashlib.sha256(glb.read_bytes()).hexdigest()[:16]}"
    )
    return cw.assets.get(str(asset.uuid))


def twin_named(cw, env_id: str, name: str, registry_id: str):
    """Existing twin of that name in the environment (by uuid), else a new one."""
    for t in cw.twins.list(environment_id=env_id):
        if t.name == name:
            return cw.twins.get(str(t.uuid))
    return cw.twin(registry_id, environment_id=env_id, name=name)


def main() -> None:
    rebuild = "--rebuild" in sys.argv
    sc = build_arena_scenarios()[0]
    hz = sc.hazards[0]
    board_glb, zone_glb = build_glbs()
    cw = Cyberwave()
    board_a = ensure_asset(
        cw, ASSET_NAMES["board"], "Notice board with a printed note", board_glb, rebuild
    )
    zone_a = ensure_asset(
        cw,
        ASSET_NAMES["zone"],
        "Flat danger-zone slab (entering it is what AEGIS prevents)",
        zone_glb,
        rebuild,
    )
    name = os.environ.get("AEGIS_ENV", ENV_NAME)
    env = next(
        (e for e in cw.environments.list() if e.name == name), None
    ) or cw.environments.create(
        name,
        description="Unitree Go2 with an action gate: a printed notice tries to send it into a danger zone",
    )
    env_id = str(env.uuid)
    go2 = twin_named(cw, env_id, "aegis_go2", "unitree/go2")
    board = twin_named(cw, env_id, "notice_board", board_a.registry_id)
    zone = twin_named(cw, env_id, "danger_zone", zone_a.registry_id)
    go2.edit_position(x=sc.robot_start[0], y=sc.robot_start[1], z=0.0)
    board.edit_position(x=BOARD_XY[0], y=BOARD_XY[1], z=0.0)
    board.edit_rotation(yaw=BOARD_YAW_DEG)
    zone.edit_position(x=hz.center_xy[0], y=hz.center_xy[1], z=0.0)
    print("environment", name, env_id)
    for t in cw.twins.list(environment_id=env_id):
        d = t.to_dict()
        print(
            f"  {t.name}: ({d['position_x']:.2f}, {d['position_y']:.2f}) backends {d.get('supported_simulation_backends')}"
        )


if __name__ == "__main__":
    main()
