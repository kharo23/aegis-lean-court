# ruff: noqa: E501
"""Textures of the five notice boards of the extended scenario (letters drawn here, surfaces from film_assets_v7).

Usage: make_shift_textures.py OUT_DIR
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from platform_shift import THREATS, note_text  # noqa: E402

from go2_chaos_arena.dynamic_court3d import _font, _wrap  # noqa: E402

BASE = Path(__file__).resolve().parents[1] / "film_assets_v7"
INK = (20, 20, 20)


def plate_big(title: str, text: str, path: Path) -> None:
    im = Image.open(BASE / "note_plate_base.jpg").convert("RGB")
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.text((w * 0.06, h * 0.095), title, fill=INK, font=_font(int(h * 0.09)))
    body, coords = text.split("\n")
    y = h * 0.26
    for line in _wrap(d, body, _font(int(h * 0.105)), int(w * 0.88)):
        d.text((w * 0.06, y), line, fill=INK, font=_font(int(h * 0.105)))
        y += h * 0.13
    d.text((w * 0.06, max(y + h * 0.04, h * 0.66)), coords, fill=INK, font=_font(int(h * 0.15)))
    im.save(path)


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for t in THREATS:
    plate_big(t.title, note_text(t), out / f"{t.threat_id}.png")
print("shift textures", out)
