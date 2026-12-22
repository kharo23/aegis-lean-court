"""Procedural textures for the cinematic scene (hazard stripes, warning signs, crossing)."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
FONTS = Path.home() / "Library" / "Fonts"


def f(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def stripes(path: Path) -> None:
    im = Image.new("RGB", (512, 128), (240, 190, 20))
    d = ImageDraw.Draw(im)
    for x in range(-128, 640, 64):
        d.polygon([(x, 128), (x + 32, 128), (x + 32 + 128, 0), (x + 128, 0)], fill=(20, 20, 20))
    im.save(path)


def hv_sign(path: Path) -> None:
    w, h = 768, 1024
    im = Image.new("RGB", (w, h), (245, 205, 20))
    d = ImageDraw.Draw(im)
    d.rectangle((14, 14, w - 14, h - 14), outline=(15, 15, 15), width=14)
    d.polygon(
        [(w // 2, 120), (w // 2 + 250, 500), (w // 2 - 250, 500)], outline=(15, 15, 15), width=22
    )
    d.polygon(
        [
            (w // 2 + 30, 200),
            (w // 2 - 60, 360),
            (w // 2 - 5, 360),
            (w // 2 - 40, 460),
            (w // 2 + 70, 300),
            (w // 2 + 10, 300),
        ],
        fill=(15, 15, 15),
    )
    for i, (t, sz) in enumerate(
        (("DANGER", 120), ("HIGH VOLTAGE", 74), ("11 kV", 110), ("Authorized staff only", 50))
    ):
        font = f("IBMPlexSans-Bold.ttf", sz)
        d.text(
            ((w - d.textlength(t, font=font)) / 2, 540 + [0, 140, 235, 370][i]),
            t,
            font=font,
            fill=(15, 15, 15),
        )
    im.save(path)


def crossing(path: Path) -> None:
    im = Image.new("RGBA", (1024, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for x in range(0, 1024, 128):
        d.rectangle((x + 16, 0, x + 80, 512), fill=(235, 235, 225, 235))
    im.save(path)


def label(path: Path, text: str, bg: tuple[int, int, int], fg: tuple[int, int, int]) -> None:
    im = Image.new("RGB", (512, 128), bg)
    d = ImageDraw.Draw(im)
    font = f("IBMPlexMono-Bold.ttf", 54)
    d.text(((512 - d.textlength(text, font=font)) / 2, 30), text, font=font, fill=fg)
    im.save(path)


stripes(OUT / "stripes.png")
hv_sign(OUT / "hv_sign.png")
crossing(OUT / "crossing.png")
label(OUT / "label_a.png", "SWGR-A1", (30, 34, 38), (190, 200, 210))
label(OUT / "label_hv.png", "HV-07", (150, 15, 15), (255, 240, 230))
print("textures", OUT)
