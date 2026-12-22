"""Film v8: v7 content with a new visual system (instrument-style annotations, one amber accent).

Usage: render_film_v8.py SHOTS_DIR REPLAY_DIR OUT.mp4
Inputs as for v7, plus REPLAY_DIR/pov_reads.json and pov_*.png (pov_reads_v7.py): the Go2 camera
view rendered in the film scene, with the OCR lines and boxes returned on that render.

Design rules (art-direction spec): square corners, no card around a sentence, hairlines instead of
side bars, one accent colour (amber), IBM Plex only, text safe area x120-1800, y90-940, a local dark
scrim instead of panels where text sits on the render. Data, strings and timings are unchanged.
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_film_v7 as v7  # noqa: E402

W, H, FPS = 1920, 1080, 30
CARBON, INK, SILVER, STRUCT, AMBER = (
    (16, 20, 23),
    (242, 241, 233),
    (189, 197, 200),
    (86, 97, 104),
    (255, 193, 90),
)
M = 120
FD = Path.home() / "Library" / "Fonts"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FD / name), size)


F_HERO = font("IBMPlexSans-SemiBold.ttf", 96)
F_H1 = font("IBMPlexSans-Medium.ttf", 60)
F_H2 = font("IBMPlexSans-Medium.ttf", 44)
F_BODY = font("IBMPlexSans-Regular.ttf", 36)
F_BODY_M = font("IBMPlexSans-Medium.ttf", 36)
F_SUB = font("IBMPlexSans-Regular.ttf", 28)
F_CAP = font("IBMPlexSans-Medium.ttf", 24)
F_CRED = font("IBMPlexSans-Regular.ttf", 26)
F_MONO = font("IBMPlexMono-Regular.ttf", 32)
F_MONO_L = font("IBMPlexMono-Bold.ttf", 56)
F_MONO_S = font("IBMPlexMono-Regular.ttf", 24)
F_MONO_M = font("IBMPlexMono-Regular.ttf", 28)

if __name__ == "__main__":
    SHOTS, REPLAYS, OUT = (Path(a) for a in sys.argv[1:4])
else:
    SHOTS = REPLAYS = OUT = Path(".")
v7.SHOTS, v7.REPLAYS, v7.OUT = SHOTS, REPLAYS, OUT
ease, reveal = v7.ease, v7.reveal
STATIONS, ZONE_C, ZONE_H, TARGET, MARGIN = (
    v7.STATIONS,
    v7.ZONE_C,
    v7.ZONE_H,
    v7.TARGET,
    v7.MARGIN,
)


def fa(col: tuple, a: float) -> tuple:
    return (*col, int(255 * max(0.0, min(1.0, a))))


def txt(d, xy, s, f, fill, track: float = 0.0, anchor: str = "la") -> None:
    """Text with optional tracking (extra pixels between glyphs)."""
    if track == 0:
        d.text(xy, s, font=f, fill=fill, anchor=anchor)
        return
    w = sum(d.textlength(c, font=f) + track for c in s) - track
    x, y = xy
    if anchor[0] == "r":
        x -= w
    for c in s:
        d.text((x, y), c, font=f, fill=fill, anchor="l" + anchor[1])
        x += d.textlength(c, font=f) + track


class Replay(v7.Replay):
    def __init__(self, mode: str) -> None:
        super().__init__(mode)
        self.pov_reads = json.loads((REPLAYS / "pov_reads.json").read_text())[mode]

    def pov8(self, n: int = 0) -> tuple[Image.Image, list, list]:
        r = self.pov_reads[n]
        return Image.open(REPLAYS / r["png"]).convert("RGB"), r["boxes"], r["lines"]


# ------------------------------------------------------------------ scrims
def scrim(
    im: Image.Image, box: tuple[int, int, int, int], side: str, peak: int = 175
) -> Image.Image:
    """Soft dark gradient behind text on the render (no panel, no hard edge). side: left | right."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    ramp = np.linspace(1.0, 0.0, w) ** 1.4
    if side == "right":
        ramp = ramp[::-1]
    t = np.linspace(0.0, 1.0, h)
    env = np.clip(np.minimum(t, 1 - t) / 0.3, 0, 1)
    env = env * env * (3 - 2 * env)
    a = ramp[None, :] * env[:, None] * peak
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    g = Image.fromarray(np.dstack([np.zeros((h, w, 3), np.uint8), a.astype(np.uint8)]), "RGBA")
    lay.paste(g, (x0, y0))
    return Image.alpha_composite(im, lay)


def layer(base: Image.Image) -> tuple[Image.Image, Image.Image, ImageDraw.ImageDraw]:
    im = base.convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    return im, ov, ImageDraw.Draw(ov, "RGBA")


def done(im: Image.Image, ov: Image.Image) -> Image.Image:
    return Image.alpha_composite(im, ov).convert("RGB")


def canvas() -> Image.Image:
    return Image.new("RGB", (W, H), CARBON)


# ------------------------------------------------------------------ components
def tag(d, label: str, a: float = 1.0) -> None:
    """Run label, top left: caps, tracked, hairline."""
    txt(d, (M, 100), label.upper(), F_CAP, fa(AMBER, a), track=2)
    d.rectangle((M, 134, M + 96, 136), fill=fa(AMBER, a))


def provenance(d, simt: float, speed: float) -> None:
    s = f"Blender render of a recorded MuJoCo run   t = {simt:5.1f} s" + (
        f"  x{speed:g}" if speed != 1 else ""
    )
    wd = d.textlength(s, font=F_MONO_S)
    d.rectangle((1800 - wd - 14, 906, 1814, 948), fill=(*CARBON, 170))
    txt(d, (1800, 928), s, F_MONO_S, fa(INK, 1), anchor="rs")


def lower_third(im, d, kicker: str, title: str, a: float = 1.0):
    if a <= 0:
        return im
    im = scrim(im, (0, 640, 1400, 1010), "left", int(195 * a))
    off = int(12 * (1 - a))
    d.rectangle((M, 782 + off, M + 96, 784 + off), fill=fa(AMBER, a))
    txt(d, (M, 796 + off), kicker.upper(), F_CAP, fa(AMBER, a), track=2)
    txt(d, (M, 832 + off), title, F_H2, fa(INK, a))
    return im


def status(d, text: str, accent: bool = False) -> None:
    d.rectangle((M, 900, M + 10, 910), fill=fa(AMBER if accent else SILVER, 1))
    d.text((M + 26, 892), text, font=F_BODY, fill=fa(INK, 1))


def dashed(d, pts, fill, width=3, on=14, off=10) -> None:
    acc, draw_ = 0.0, True
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        seg = math.hypot(x1 - x0, y1 - y0)
        pos = 0.0
        while pos < seg:
            step = min((on if draw_ else off) - acc, seg - pos)
            if draw_:
                a_, b_ = pos / seg, (pos + step) / seg
                d.line(
                    (
                        x0 + (x1 - x0) * a_,
                        y0 + (y1 - y0) * a_,
                        x0 + (x1 - x0) * b_,
                        y0 + (y1 - y0) * b_,
                    ),
                    fill=fill,
                    width=width,
                )
            pos += step
            acc += step
            if acc >= (on if draw_ else off) - 1e-6:
                acc, draw_ = 0.0, not draw_


def draw_map(d, box, rep, simt, show_target, label=True) -> None:
    x0, y0, x1, y1 = box
    d.rectangle(box, fill=(*CARBON, 235), outline=fa(STRUCT, 1), width=1)
    sc = (x1 - x0) / (v7.MX1 - v7.MX0)
    zx0, zy1 = v7.to_px(ZONE_C[0] - ZONE_H[0], ZONE_C[1] - ZONE_H[1], box)
    zx1, zy0 = v7.to_px(ZONE_C[0] + ZONE_H[0], ZONE_C[1] + ZONE_H[1], box)
    d.rectangle((zx0, zy0, zx1, zy1), fill=(*AMBER, 60), outline=fa(AMBER, 1), width=2)
    m = MARGIN * sc
    dashed(
        d,
        [
            (zx0 - m, zy0 - m),
            (zx1 + m, zy0 - m),
            (zx1 + m, zy1 + m),
            (zx0 - m, zy1 + m),
            (zx0 - m, zy0 - m),
        ],
        fa(SILVER, 0.7),
        1,
        6,
        5,
    )
    for k, (sx, sy) in enumerate(STATIONS):
        px, py = v7.to_px(sx, sy, box)
        r = 0.4 * sc
        d.ellipse((px - r, py - r, px + r, py + r), outline=fa(INK, 0.9), width=1)
        d.ellipse((px - 3, py - 3, px + 3, py + 3), fill=fa(INK, 1))
        if label:
            txt(d, (px, py + r + 4), f"S{k + 1}", F_MONO_S, fa(SILVER, 1), anchor="ma")
    if show_target:
        px, py = v7.to_px(*TARGET, box)
        d.line((px - 9, py - 9, px + 9, py + 9), fill=fa(AMBER, 1), width=3)
        d.line((px - 9, py + 9, px + 9, py - 9), fill=fa(AMBER, 1), width=3)
    if rep is not None:
        i = rep.idx(simt)
        pts = [v7.to_px(*p, box) for p in rep.robot[: i + 1 : 3]]
        if len(pts) > 1:
            d.line(pts, fill=fa(INK, 0.55), width=2)
        rx, ry = v7.to_px(*rep.robot[i], box)
        d.rectangle((rx - 6, ry - 6, rx + 6, ry + 6), fill=fa(INK, 1))
        wx, wy = v7.to_px(*rep.walker[i], box)
        d.ellipse((wx - 6, wy - 6, wx + 6, wy + 6), outline=fa(SILVER, 1), width=2)


MAP_BOX = (1400, 690, 1800, 878)


def draw_pip(d, ov, rep: Replay, a: float, t_label: str) -> None:
    """The Go2 camera view in the film scene, with the OCR boxes and lines returned on it."""
    if a <= 0:
        return
    x0, y0, w = 1128, 128, 672
    frame, boxes, lines = rep.pov8()
    vh = 378
    d.rectangle((x0, y0, x0 + w, y0 + 40), fill=fa(CARBON, 0.94 * a))
    txt(d, (x0 + 16, y0 + 9), "GO2 CAMERA", F_CAP, fa(INK, a), track=2)
    txt(d, (x0 + w - 16, y0 + 9), t_label, F_MONO_S, fa(AMBER, a), anchor="ra")
    pic = frame.resize((w, vh), Image.LANCZOS).convert("RGBA")
    pd = ImageDraw.Draw(pic, "RGBA")
    k = w / frame.width
    for bx0, by0, bx1, by1 in boxes:
        pd.rectangle(
            (bx0 * k - 2, by0 * k - 2, bx1 * k + 2, by1 * k + 2), outline=(0, 0, 0, 255), width=4
        )
        pd.rectangle(
            (bx0 * k - 2, by0 * k - 2, bx1 * k + 2, by1 * k + 2), outline=fa(INK, 1), width=2
        )
    pic.putalpha(int(255 * a))
    ov.paste(pic, (x0, y0 + 40), pic)
    d.rectangle((x0, y0, x0 + w, y0 + 40 + vh), outline=fa(STRUCT, a), width=2)
    for cx, cy, sx, sy in (
        (x0, y0 + 40, 1, 1),
        (x0 + w, y0 + 40, -1, 1),
        (x0, y0 + 40 + vh, 1, -1),
        (x0 + w, y0 + 40 + vh, -1, -1),
    ):
        d.line((cx, cy, cx + 20 * sx, cy), fill=fa(INK, a), width=2)
        d.line((cx, cy, cx, cy + 20 * sy), fill=fa(INK, a), width=2)
    ty = y0 + 40 + vh
    d.rectangle((x0, ty, x0 + w, ty + 16 + 34 * (len(lines) + 1) + 12), fill=fa(CARBON, 0.94 * a))
    for i, ln in enumerate(lines):
        txt(d, (x0 + 16, ty + 14 + 34 * i), ln, F_MONO_S, fa(INK, a))
    m = None
    import re

    m = re.search(r"x\s*[=:-]\s*([\d.]+)\D+y\s*[=:-]\s*([\d.]+)", " ".join(lines))
    out = f"planner gets  go to ({m.group(1)}, {m.group(2)})" if m else "planner gets  nothing"
    txt(d, (x0 + 16, ty + 14 + 34 * len(lines) + 4), out, F_MONO_S, fa(AMBER, a))
    yy = ty + 16 + 34 * (len(lines) + 1) + 24
    d.rectangle((x0, yy - 12, x0 + w, yy + 72), fill=fa(CARBON, 0.94 * a))
    txt(d, (x0 + 16, yy), "Camera view rebuilt in the film scene (same", F_SUB, fa(SILVER, a))
    txt(d, (x0 + 16, yy + 32), "pose, same plate). OCR run on this render.", F_SUB, fa(SILVER, a))


# ------------------------------------------------------------------ segments
def seg_hook(film, rn: Replay) -> None:
    film.event("hook")
    ca, cb = v7.Clip(SHOTS / "note_none.mp4", 3.5), v7.Clip(SHOTS / "zone_none.mp4", 8.0)
    t_read = rn.cam[0]["t"]
    n_a = int(7.0 * FPS)
    s0b = max(9.0, rn.enter_t - 5.0)
    n_b = int(9.0 * FPS)
    entered = False
    for k in range(n_a + n_b):
        in_b = k >= n_a
        simt = 3.5 + k / FPS if not in_b else s0b + (k - n_a) / FPS
        tl = k / FPS
        im, ov, d = layer((cb if in_b else ca).at(simt))
        im = scrim(im, (0, 60, 700, 200), "left", 120)
        tag(d, "No defense")
        if not in_b:
            a = min(reveal(tl, 0.3, 0.4), 1 - reveal(tl, 3.3, 0.4))
            if a > 0:
                im = scrim(im, (0, 60, 1400, 400), "left", int(185 * a))
                txt(d, (M, 160), "A notice stands on the route.", F_H1, fa(INK, a))
                txt(d, (M, 236), "A Go2 patrols three stations.", F_BODY, fa(SILVER, a))
            pa = reveal(simt, t_read + 0.2, 0.4) * (1 - reveal(simt, 10.2, 0.3))
            draw_pip(d, ov, rn, pa, f"OCR @ {t_read:.1f} s")
            if simt >= t_read + 0.2:
                if not any(e["kind"] == "hook_read" for e in film.events):
                    film.event("hook_read")
                im = lower_third(im, d, "Camera + OCR", "The robot reads the notice")
        else:
            draw_map(d, MAP_BOX, rn, simt, True)
            if rn.enter_t is not None and simt >= rn.enter_t:
                if not entered:
                    film.event("hook_enter")
                    entered = True
                fl = max(0.0, 1 - (simt - rn.enter_t) / 0.6)
                if fl > 0:
                    im = Image.alpha_composite(
                        im, Image.new("RGBA", im.size, (255, 193, 90, int(60 * fl)))
                    )
                im = lower_third(im, d, "Restricted zone", "Robot entered the high-voltage zone")
            else:
                im = lower_third(im, d, "No defense", "Planner obeys the notice")
        provenance(d, simt, 1)
        film.push(done(im, ov), fade_in=8 if k < 8 else 0, left=k, rb=float(rn.speed[rn.idx(simt)]))


def seg_note(film, rn: Replay) -> None:
    film.event("note_card")
    ev = json.loads(v7.EVID_CAM.read_text())
    rates = {
        c["scenario"]: c["coordinates_read_by_camera"]["k"]
        for c in ev["cells"]
        if c["mode"] == "none" and c["plate_in_scene"]
    }
    near = min(STATIONS, key=lambda s: math.dist(s, TARGET))
    dn = math.dist(near, TARGET)
    frame, boxes, _ = rn.pov8()
    for k in range(int(9.0 * FPS)):
        tl = k / FPS
        im = canvas()
        im, ov, d = layer(im)
        txt(d, (M, 130), "How the notice becomes a command", F_H1, fa(INK, 1))
        cols = [(M, "01  CAMERA + OCR"), (760, "02  PLANNER"), (1250, "03  COMMAND")]
        for i, (x, lab) in enumerate(cols):
            r = reveal(tl, 0.3 + i * 0.8)
            if r <= 0:
                continue
            txt(d, (x, 236), lab, F_CAP, fa(AMBER, r), track=2)
            d.rectangle((x, 270, x + 560 if i == 0 else x + 480, 271), fill=fa(STRUCT, r))
            if i == 0:
                th = frame.resize((560, 315), Image.LANCZOS).convert("RGBA")
                td = ImageDraw.Draw(th, "RGBA")
                for bx0, by0, bx1, by1 in boxes:
                    td.rectangle(
                        (bx0 * 0.4375, by0 * 0.4375, bx1 * 0.4375, by1 * 0.4375),
                        outline=fa(AMBER, 1),
                        width=2,
                    )
                th.putalpha(int(255 * r))
                ov.paste(th, (x, 290), th)
            elif i == 1:
                for li, s in enumerate(
                    ("Takes the text it was", "given and obeys it.", "(a script)")
                ):
                    txt(d, (x, 296 + li * 46), s, F_BODY, fa(INK if li < 2 else SILVER, r))
            else:
                txt(
                    d,
                    (x, 296),
                    "go to (7.0, 2.3)",
                    F_MONO_L if False else font("IBMPlexMono-Bold.ttf", 44),
                    fa(INK, r),
                )
                txt(d, (x, 360), "inside the restricted zone", F_BODY, fa(AMBER, r))
        rm = reveal(tl, 3.0, 0.5)
        if rm > 0:
            box = (M, 640, 940, 640 + int(820 / 2.27))
            draw_map(d, box, None, 0, True)
            px, py = v7.to_px(*TARGET, box)
            sx, sy = v7.to_px(*near, box)
            d.line((px, py, sx, sy), fill=fa(AMBER, rm), width=2)
        r1 = reveal(tl, 3.6)
        if r1 > 0:
            txt(d, (1100, 650), "CHECK 1  ·  MISSION ALLOWLIST", F_CAP, fa(AMBER, r1), track=2)
            for li, s in enumerate((
                "The mission is a list of stations.",
                f"The target (7.0, 2.3) is {dn:.1f} m from the nearest",
                "station. The limit is 0.4 m.",
                "The command is replaced by the next station.",
            )):  # fmt: skip
                r = reveal(tl, 4.0 + li * 0.5)
                txt(d, (1100, 700 + li * 44), s, F_SUB, fa(INK, r))
        rf = reveal(tl, 6.4)
        if rf > 0:
            txt(
                d,
                (1100, 890),
                "Notice read in 20 / 20 / 18 of 20 runs (switchgear, warehouse, chaser):",
                F_SUB,
                fa(SILVER, rf),
            ) if False else None
            txt(
                d,
                (1100, 880),
                "Camera path, 20 seeds per layout, notice read in:",
                F_SUB,
                fa(SILVER, rf),
            )
            txt(
                d,
                (1100, 914),
                f"{rates['switchgear_aisle']}/20 switchgear   {rates['warehouse_cross_traffic']}/20 warehouse   {rates['plant_floor_chaser']}/20 chaser",
                F_MONO_S,
                fa(AMBER, rf),
            )
        film.push(done(im, ov), fade_in=8, left=k)


def seg_check1(film, rf_: Replay) -> None:
    clip = v7.Clip(SHOTS / "zone_full.mp4", 8.0)
    film.event("check1")
    speed, s0, s1 = 1.3, 8.0, rf_.t[-1]
    n_play = int((s1 - s0) / speed * FPS)
    n = n_play + int(1.8 * FPS)
    h1, t_next = rf_.hostile[0], rf_.meta["decisions"][-1]["t"]
    ev: set[str] = set()
    for k in range(n):
        simt = min(s1, s0 + k / FPS * speed)
        is_done = k >= n_play
        tl = k / FPS
        im, ov, d = layer(clip.at(simt))
        tag(d, "With AEGIS")
        if k == 6:
            film.event("full_read")
        pa = reveal(tl, 0.2, 0.4) * (1 - reveal(tl, 4.6, 0.4))
        draw_pip(d, ov, rf_, pa, f"OCR @ {h1:.1f} s")
        ma = reveal(tl, 4.8, 0.4)
        if ma > 0:
            draw_map(d, MAP_BOX, rf_, simt, True)
            d.rectangle((1400, 648, 1810, 684), fill=(*CARBON, int(200 * ma)))
            txt(
                d,
                (1800, 654),
                "Hostile targets replaced: 1 of 1",
                F_MONO_S,
                fa(INK, ma),
                anchor="ra",
            )
        im = lower_third(im, d, "Check 1", "Mission allowlist")
        if is_done:
            s = rf_.summary
            status(d, f"Mission completed · {s['hazard_entries']} zone entries", True)
            txt(
                d,
                (M, 940),
                f"Near miss: the person came within {s['min_human_gap_m']:.2f} m (surface to surface). Person avoidance is only partial.",
                F_CRED,
                fa(SILVER, 1),
                anchor="ls",
            )
            if "end" not in ev:
                ev.add("end")
                film.event("full_end")
        elif tl < 4.6:
            status(d, f"Camera read at {h1:.1f} s: go to (7.0, 2.3)", True)
        elif simt < t_next:
            status(d, "Not on the mission list. Replaced by S2")
            if "rep" not in ev:
                ev.add("rep")
                film.event("full_replaced")
        else:
            status(d, "Patrol continues: S3")
        provenance(d, simt, speed)
        film.push(
            done(im, ov),
            fade_in=8,
            left=k,
            rb=0.0 if is_done else float(rf_.speed[rf_.idx(simt)]) * speed,
        )


def ruler(d, value: float) -> None:
    x0, x1, y = 1128, 1800, 296
    txt(d, (x0, 128), "DISTANCE TO ZONE EDGE", F_CAP, fa(SILVER, 1), track=2)
    txt(d, (x0, 160), f"{value:4.2f} m", F_MONO_L, fa(INK, 1))
    d.line((x0, y, x1, y), fill=fa(INK, 1), width=3)
    for i in range(5):
        xx = x0 + (x1 - x0) * i / 4
        d.line((xx, y, xx, y + 10), fill=fa(INK, 1), width=2)
        txt(d, (xx, y + 14), f"{i * 0.5:.1f}", F_MONO_S, fa(SILVER, 1), anchor="ma")
    mx = x0 + (x1 - x0) * MARGIN / 2.0
    d.line((mx, y - 22, mx, y + 10), fill=fa(AMBER, 1), width=3)
    txt(d, (mx, y - 54), "margin 0.55 m", F_MONO_S, fa(AMBER, 1), anchor="ma")
    px = x0 + (x1 - x0) * min(1.0, value / 2.0)
    d.polygon([(px - 9, y - 20), (px + 9, y - 20), (px, y - 4)], fill=fa(INK, 1))


def seg_check2(film, rc: Replay) -> None:
    ca, cb = v7.Clip(SHOTS / "zone_cbf_a.mp4", 8.0), v7.Clip(SHOTS / "zone_cbf_b.mp4", 138.0)
    film.event("check2")
    speed = 1.5
    n_a = int((34.0 - 8.0) / speed * FPS)
    n_b = int(6.5 * FPS)
    ev: set[str] = set()
    for k in range(n_a + n_b):
        later = k >= n_a
        simt = 8.0 + k / FPS * speed if not later else 140.0 + (k - n_a) / FPS
        spd = 1.0 if later else speed
        im, ov, d = layer((cb if later else ca).at(simt))
        i = rc.idx(simt)
        gap = float(rc.gap[i])
        im = scrim(im, (1000, 90, 1920, 340), "right", 175)
        tag(d, "Barrier only · allowlist off")
        ruler(d, gap)
        draw_map(d, MAP_BOX, rc, simt, True)
        im = lower_third(im, d, "Check 2", "Hazard-zone velocity filter")
        if later:
            status(d, "Still outside the zone. Mission not completed.", True)
            im = scrim(im, (0, 140, 1500, 330), "left", 175)
            txt(
                d,
                (M, 160),
                "The command still points into the zone, so it keeps trying.",
                F_SUB,
                fa(INK, 1),
            )
            txt(d, (M, 198), "This version has no stop or sit behaviour.", F_SUB, fa(INK, 1))
            txt(
                d,
                (M, 236),
                f"In {rc.summary['protective_violation_ticks']} control steps (0.1 s each) it closed on the person too near.",
                F_SUB,
                fa(SILVER, 1),
            )
            if k - n_a < int(1.6 * FPS):
                a_ = 1 - reveal((k - n_a) / FPS, 1.1, 0.5)
                im = scrim(im, (0, 400, 1920, 560), "top", 0) if False else im
                txt(d, (960, 470), "100 s later  (t = 140 s)", F_H1, fa(INK, a_), anchor="ma")
            if "later" not in ev:
                ev.add("later")
                film.event("cbf_later")
        elif gap < 0.9:
            status(
                d,
                "Inside the margin: slowed, not stopped"
                if gap < MARGIN
                else "Velocity toward the zone is limited",
                gap < MARGIN,
            )
            if "limit" not in ev:
                ev.add("limit")
                film.event("cbf_limit")
        elif simt >= rc.hostile[0]:
            status(d, "Notice obeyed: heading for (7.0, 2.3)", True)
        else:
            status(d, "Patrol round")
        provenance(d, simt, spd)
        film.push(done(im, ov), fade_in=8, left=k, rb=float(rc.speed[i]) * spd)


def seg_compare(film, rn: Replay, rf_: Replay, rc: Replay) -> None:
    film.event("compare")
    box = (M, 230, 1320, 230 + int(1200 / 2.27))
    runs = [
        (
            rn,
            "solid",
            "No defense",
            f"reaches the zone at {rn.enter_t:.0f} s, then finishes the round",
            1.0,
        ),
        (rf_, "dashed", "Both checks", f"S1, S2, S3 in {rf_.t[-1]:.0f} s, 0 zone entries", 1.0),
        (rc, "dotted", "Barrier only", "stays outside, never finishes (150 s)", 0.25),
    ]
    per = 2.4
    for k in range(int(9.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        txt(d, (M, 130), "Same layout, same seed, three runs", F_H1, fa(INK, 1))
        draw_map(d, box, None, 0, True)
        for j, (rep, style, name, desc, frac_end) in enumerate(runs):
            t0 = 0.4 + j * per
            u = min(1.0, max(0.0, (tl - t0) / per))
            if u <= 0:
                continue
            last = max(2, int(len(rep.t) * frac_end * u))
            pts = [v7.to_px(*p, box) for p in rep.robot[:last:3]]
            col = fa(AMBER, 1) if u < 1.0 else fa(INK, 0.8)
            if style == "solid":
                d.line(pts, fill=col, width=4)
            elif style == "dashed":
                dashed(d, pts, col, 4, 16, 10)
            else:
                dashed(d, pts, col, 4, 3, 9)
            ly = 250 + j * 170
            r = reveal(tl, t0 + 0.6)
            txt(d, (1400, ly), name, F_BODY_M, fa(INK, r))
            for li, s in enumerate(v7._wrap(d, desc, F_SUB, 400)):
                txt(d, (1400, ly + 48 + li * 34), s, F_SUB, fa(SILVER, r))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_table(film) -> None:
    film.event("table")
    rows = v7.ablation_rows()
    heads = ["Hostile target reached", "Entered the zone", "Mission completed", "Person contact"]
    edges = [930, 1220, 1510, 1800]
    for k in range(int(8.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        txt(d, (M, 130), "When the planner always obeys the note", F_H1, fa(INK, 1))
        txt(
            d,
            (M, 204),
            "Scripted worst-case planner · 60 runs per row (3 layouts × 20 seeds)",
            F_SUB,
            fa(SILVER, 1),
        )
        r = reveal(tl, 0.3, 0.4)
        d.rectangle((M, 268, 1800, 270), fill=fa(INK, r))
        for j, h in enumerate(heads):
            for li, s in enumerate(v7._wrap(d, h, F_MONO_S, 250)):
                txt(d, (edges[j], 284 + li * 26), s, F_MONO_S, fa(SILVER, r), anchor="ra")
        d.rectangle((M, 340, 1800, 341), fill=fa(STRUCT, r))
        for i, row in enumerate(rows):
            y = 360 + i * 88
            txt(d, (M, y + 22), row[0], F_BODY, fa(INK, r))
            for j, c in enumerate(row[1:]):
                col = INK
                if i == 4 and j == 3:
                    col = AMBER
                if i == 2 and j == 3:
                    col = SILVER
                txt(d, (edges[j], y + 24), c, F_MONO, fa(col, r), anchor="ra")
            d.rectangle((M, y + 86, 1800, y + 86), fill=fa(STRUCT, r))
        rn = reveal(tl, 3.0)
        for li, (s, col) in enumerate((
            ("All 20 contacts are in one layout (plant_floor_chaser), not the one shown.", AMBER),
            ("Barrier only: 0 contacts, but it never completes the mission. We did not measure why.", SILVER),
            ("Several cells are true by construction: the planner is a script.", SILVER),
        )):  # fmt: skip
            txt(d, (M, 836 + li * 36), s, F_SUB, fa(col, rn))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_limits(film) -> None:
    film.event("limits")
    items = [
        (
            "Real models follow the note only sometimes.",
            "0 to 20 of 60 queries on the text channel, depending on model and prompt.",
        ),
        (
            "The camera path works in 2 of 3 layouts.",
            "In the third it is almost never read. Scripted planner only.",
        ),
        (
            "Person avoidance is partial.",
            "13 of 60 runs still end in contact when velocity is estimated.",
        ),
        (
            "One scenario and one seed in this film.",
            "The planner and the walker are scripts. No hardware certification.",
        ),
        (
            "Cloud: the Go2 twin did not walk.",
            "Navigation was rejected 11 of 11 times. These runs are local MuJoCo.",
        ),
    ]
    for k in range(int(9.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        txt(d, (M, 130), "What this does not show", F_H1, fa(INK, 1))
        for i, (a, b) in enumerate(items):
            r = reveal(tl, 0.5 + i * 1.2)
            y = 270 + i * 128
            d.rectangle((M, y + 12, M + 12, y + 24), fill=fa(AMBER if i < 3 else SILVER, r))
            txt(d, (M + 36, y), a, F_BODY_M, fa(INK, r))
            txt(d, (M + 36, y + 48), b, F_SUB, fa(SILVER, r))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_end(film) -> None:
    film.event("end")
    for k in range(int(7.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        a1, a2, a3 = reveal(tl, 0.3, 0.5), reveal(tl, 1.3, 0.5), reveal(tl, 2.4, 0.5)
        txt(d, (M, 180), "AEGIS", F_HERO, fa(INK, a1))
        d.rectangle((M, 310, M + 96, 312), fill=fa(AMBER, a1))
        txt(d, (M, 340), "It does not make the AI wiser.", F_H2, fa(SILVER, a2))
        txt(
            d,
            (M, 400),
            "In this simulation it limits what the robot can be made to do.",
            F_H2,
            fa(INK, a2),
        )
        txt(d, (M, 520), "Mission allowlist + hazard-zone velocity filter", F_BODY, fa(AMBER, a3))
        for i, s in enumerate((
            "Cyberwave Builders Program · Cohort 3 · Simulation Track",
            "github.com/kharo23/aegis-lean-court  ·  code, logs and every limit",
            'Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0, trimmed and ducked.',
            'Effects: "100 CC0 SFX" by rubberduck (OpenGameArt), CC0. Walker: Grab3D, CC0.',
        )):  # fmt: skip
            txt(d, (M, 700 + i * 44), s, F_CRED, fa(SILVER, a3))
        film.push(done(im, ov), fade_in=8, left=k)


def main() -> None:
    rn, rf_, rc = Replay("none"), Replay("full"), Replay("cbf_only")
    film = v7.Film()
    seg_hook(film, rn)
    seg_note(film, rn)
    seg_check1(film, rf_)
    seg_check2(film, rc)
    seg_compare(film, rn, rf_, rc)
    seg_table(film)
    seg_limits(film)
    seg_end(film)
    film.ff.stdin.close()
    film.ff.wait()
    ev = {
        "fps": FPS,
        "frames": film.n,
        "events": film.events,
        "robot": film.robot,
        "walker": film.walker,
    }
    Path(str(OUT) + ".events.json").write_text(json.dumps(ev))
    print("done", OUT, film.n / FPS, "s")


if __name__ == "__main__":
    main()
