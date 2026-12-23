# ruff: noqa: E501
"""Download the CC0 models and textures of the showcase warehouse (not stored in the repository).

    python scripts/fetch_scene_assets.py OUT_DIR
Sources, both CC0 1.0: Poly Haven (polyhaven.com/license) for props and textures, Grab3D (grab3d.com/license) for the
worker. Poly Haven files are checked against the md5 its API publishes, the worker against a fixed sha256.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

UA = {"User-Agent": "aegis-scene-assets"}
MODELS = (
    "power_box_01 utility_box_02 Barrel_01 barrel_03 propane_tank korean_fire_extinguisher_01 wooden_crate_01 "
    "wooden_crate_02 cardboard_box_01 plastic_crate_02 worn_metal_rack hanging_industrial_lamp hand_truck tool_cart "
    "concrete_road_barrier_02 security_camera_01 metal_jerrycan portable_generator"
).split()
TEXTURES = ("concrete_floor_worn_001", "concrete_wall_008")
WORKER_URL = "https://grab3d.com/dl/construction-worker-rigged/construction-worker-rigged.glb"
WORKER_SHA256 = "4f0a51d4d1108c5b3d70be25be97bce18984a9e0923dc6feb1ec3d63c4154b81"


def get(url: str) -> bytes:
    if not url.startswith("https://"):
        raise SystemExit(f"refusing a non-https url: {url}")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:  # noqa: S310
        return r.read()


def save(path: Path, url: str, md5: str) -> None:
    data = get(url)
    if hashlib.md5(data).hexdigest() != md5:  # noqa: S324 (integrity check against the publisher's list)
        raise SystemExit(f"md5 mismatch: {url}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    for name in MODELS:
        g = json.loads(get(f"https://api.polyhaven.com/files/{name}"))["gltf"]["1k"]["gltf"]
        folder = out / name
        save(folder / f"{name}.gltf", g["url"], g["md5"])
        for rel, f in g.get("include", {}).items():
            target = (folder / rel).resolve()
            if not target.is_relative_to(folder):
                raise SystemExit(f"path outside the asset folder: {rel}")
            save(target, f["url"], f["md5"])
    for name in TEXTURES:
        f = json.loads(get(f"https://api.polyhaven.com/files/{name}"))["Diffuse"]["2k"]["jpg"]
        save(out / name / f"{name}.jpg", f["url"], f["md5"])
    worker = get(WORKER_URL)
    if hashlib.sha256(worker).hexdigest() != WORKER_SHA256:
        raise SystemExit("sha256 mismatch: worker")
    (out / "worker").mkdir(parents=True, exist_ok=True)
    (out / "worker" / "worker.glb").write_bytes(worker)
    print("ok", out)


if __name__ == "__main__":
    main()
