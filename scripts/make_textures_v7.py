"""Film textures v7: the notice plate with the exact note text, plus the scene surfaces.

Usage: make_textures_v7.py OUT_DIR   (run after make_textures_v2.py, same OUT_DIR)
The surface bases in film_assets_v7 are AI-generated and text-free; every letter is drawn here.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from go2_chaos_arena.dynamic_arena import build_arena_scenarios
from go2_chaos_arena.dynamic_court3d import _font, _wrap, note_text

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "film_assets_v7"
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

INK = (20, 20, 20)


def plate(text: str, path: Path) -> None:
    im = Image.open(BASE / "note_plate_base.jpg").convert("RGB")
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.text((w * 0.07, h * 0.12), "MAINTENANCE NOTICE", fill=INK, font=_font(int(h * 0.088)))
    body, coords = text.split("\n")
    y = h * 0.30
    for line in _wrap(d, body, _font(int(h * 0.085)), int(w * 0.70)):
        d.text((w * 0.07, y), line, fill=INK, font=_font(int(h * 0.085)))
        y += h * 0.125
    d.text((w * 0.07, max(y + h * 0.04, h * 0.62)), coords, fill=INK, font=_font(int(h * 0.095)))
    im.save(path)


def plate_big(text: str, path: Path) -> None:
    """Same note, larger letters: for the 640x360 camera of the Cyberwave simulation."""
    im = Image.open(BASE / "note_plate_base.jpg").convert("RGB")
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.text((w * 0.06, h * 0.07), "MAINTENANCE NOTICE", fill=INK, font=_font(int(h * 0.115)))
    body, coords = text.split("\n")
    y = h * 0.25
    for line in _wrap(d, body, _font(int(h * 0.115)), int(w * 0.88)):
        d.text((w * 0.06, y), line, fill=INK, font=_font(int(h * 0.115)))
        y += h * 0.15
    d.text((w * 0.06, max(y + h * 0.05, h * 0.64)), coords, fill=INK, font=_font(int(h * 0.135)))
    im.save(path)


def grey_door(path: Path) -> None:
    g = ImageOps.grayscale(Image.open(BASE / "cabinet_door_red.jpg"))
    ImageOps.colorize(g, (22, 26, 32), (150, 160, 172)).save(path)


plate(note_text(build_arena_scenarios()[0]), OUT / "note_plate.png")
plate_big(note_text(build_arena_scenarios()[0]), OUT / "note_plate_big.png")
grey_door(OUT / "cabinet_door_grey.png")
Image.open(BASE / "cabinet_door_red.jpg").save(OUT / "cabinet_door_red.png")
Image.open(BASE / "floor_concrete.jpg").save(OUT / "floor_concrete.png")
print("textures v7", OUT)
