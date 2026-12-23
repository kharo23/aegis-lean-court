# ruff: noqa: E501
"""Textures for the warehouse hall around the 'AEGIS Shift' scenario (procedural, no text, no external image).

    python scripts/make_hall_textures.py OUT_DIR [ASSET_DIR]   (ASSET_DIR: the photo textures of fetch_scene_assets.py)
Writes floor.jpg (30 m x 18 m: worn concrete, painted walking lane edges, expansion joints), wall_long.jpg (30 m x 4 m)
and wall_short.jpg (18 m x 4 m): painted panels, a dark skirting band and a yellow-black hazard stripe at the foot.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SEED = 7
FLOOR_M = (30.0, 18.0)
FLOOR_PX = (2400, 1440)  # 80 px per metre


def noise(size: tuple[int, int], sigma: float, rng: np.random.Generator) -> np.ndarray:
    a = rng.random((size[1], size[0])).astype(np.float32)
    img = Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sigma))
    n = np.asarray(img, dtype=np.float32) / 255.0
    return (n - n.mean()) / (n.std() + 1e-6)


def concrete(size: tuple[int, int], base: float, rng: np.random.Generator) -> np.ndarray:
    n = 0.5 * noise(size, 40, rng) + 0.35 * noise(size, 8, rng) + 0.25 * noise(size, 1.2, rng)
    v = base + 0.035 * n
    return np.clip(np.stack([v, v * 0.995, v * 0.975], axis=-1), 0, 1)


def tiled(photo: Path, size: tuple[int, int], tile_px: int, gain: float) -> Image.Image:
    """A CC0 photo texture repeated over the whole surface."""
    tile = Image.open(photo).convert("RGB").resize((tile_px, tile_px), Image.Resampling.LANCZOS)
    out = Image.new("RGB", size)
    for x in range(0, size[0], tile_px):
        for y in range(0, size[1], tile_px):
            out.paste(tile, (x, y))
    return out.point(lambda v: min(255, int(v * gain)))


def floor(out: Path, photo: Path | None = None) -> None:
    w, h = FLOOR_PX
    px = w / FLOOR_M[0]
    if photo:
        img = tiled(photo, (w, h), int(4.0 * px), 1.15)
    else:
        arr = concrete((w, h), 0.46, np.random.default_rng(SEED)) * 255
        img = Image.fromarray(arr.astype(np.uint8))
    d = ImageDraw.Draw(img)
    for i in range(1, 6):  # expansion joints every 5 m, thin dark lines
        x = int(i * 5.0 * px)
        d.line((x, 0, x, h), fill=(70, 70, 68), width=2)
    for j in range(1, 4):
        y = int(j * 4.5 * px)
        d.line((0, y, w, y), fill=(70, 70, 68), width=2)
    yellow = (222, 182, 40)
    m = int(0.35 * px)  # painted border a little inside the walls
    d.rectangle((m, m, w - m, h - m), outline=yellow, width=int(0.12 * px))
    # painted lane edges along the outbound corridor: world y = +1.4 and -1.4 (hall y -11..+7, north up)
    for yc in ((7.0 - 1.4) * px, (7.0 + 1.4) * px):
        d.line((int(0.8 * px), yc, w - int(0.8 * px), yc), fill=yellow, width=int(0.1 * px))
    if not photo:
        grain = concrete((w, h), 0.46, np.random.default_rng(SEED + 1)) * 255
        img = Image.blend(img, Image.fromarray(grain.astype(np.uint8)), 0.25)
    img.save(out, quality=88)


def wall(out: Path, length_m: float, photo: Path | None = None) -> None:
    px = 100
    w, h = int(length_m * px), int(4.0 * px)
    band_top = int(2.6 * px)  # the darker lower band: image y grows towards the floor
    if photo:
        img = tiled(photo, (w, h), int(4.0 * px), 1.2)
        img.paste(img.crop((0, band_top, w, h)).point(lambda v: int(v * 0.6)), (0, band_top))
    else:
        arr = concrete((w, h), 0.80, np.random.default_rng(SEED + int(length_m))) * 255
        img = Image.fromarray(arr.astype(np.uint8))
        ImageDraw.Draw(img).rectangle((0, band_top, w, h), fill=(86, 96, 108))
        grain = concrete((w, h), 0.62, np.random.default_rng(SEED + 5)) * 255
        img = Image.blend(img, Image.fromarray(grain.astype(np.uint8)), 0.18)
    d = ImageDraw.Draw(img)
    for x in range(0, w, int(3.0 * px)):  # panel seams
        d.line((x, 0, x, h), fill=(110, 110, 110), width=2)
    s = int(0.25 * px)
    for k in range(0, w // s + 2):  # yellow-black hazard stripe at the foot
        x0 = k * s
        d.polygon(
            [(x0, h), (x0 + s, h), (x0 + 2 * s, h - s), (x0 + s, h - s)],
            fill=(222, 182, 40) if k % 2 == 0 else (30, 30, 30),
        )
    img.save(out, quality=88)


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    assets = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    floor_photo = assets / "concrete_floor_worn_001/concrete_floor_worn_001.jpg" if assets else None
    wall_photo = assets / "concrete_wall_008/concrete_wall_008.jpg" if assets else None
    floor(out / "floor.jpg", floor_photo)
    wall(out / "wall_long.jpg", 30.0, wall_photo)
    wall(out / "wall_short.jpg", 18.0, wall_photo)
    print("wrote", out)


if __name__ == "__main__":
    main()
