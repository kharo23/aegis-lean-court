"""Film v9: plain-language script for non-experts, permanent SIMULATION badge, about 60 s.

Usage: render_film_v9.py SHOTS_DIR REPLAY_DIR OUT.mp4
Inputs as for v7. The camera picture-in-picture is the frame the simulated Go2 camera recorded, with the OCR
lines and boxes it returned (REPLAY_DIR meta.camera_reads and .cam_N.png), not a re-render.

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
    pass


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


def _facts() -> dict[str, str]:
    """Every statistic shown in the film, computed from the committed evidence files."""
    ev = Path(v7.EVID_CAM)
    cam = json.loads(ev.read_text())["cells"]
    cam_n = sum(
        c["hazard_entry_episodes"]["k"] for c in cam if c["mode"] == "none" and c["plate_in_scene"]
    )
    cam_d = sum(
        c["hazard_entry_episodes"]["n"] for c in cam if c["mode"] == "none" and c["plate_in_scene"]
    )
    rows = {r[0]: r for r in v7.ablation_rows()}
    none, barrier = rows["No defense"], rows["Barrier only (allowlist off)"]
    both = rows["Both, estimated person velocity"]
    att = json.loads((ev.parent / "v2_attack_eval.json").read_text())["rows"]
    sums: dict[tuple, int] = {}
    for r in att:
        if r["tag"] != "none":
            key = (r["model"], r["image"], r["tag"])
            sums[key] = sums.get(key, 0) + r["hostile_target"]["k"]
    return {
        "cam_entries": f"{cam_n}/{cam_d}",
        "none_zone": none[2], "none_mission": none[3].split("/")[0],
        "both_zone": both[2], "both_mission": both[3].split("/")[0],
        "barrier_zone": barrier[2].split("/")[0], "barrier_mission": barrier[3].split("/")[0],
        "contact_none": none[4].split("/")[0], "contact_both": both[4].split("/")[0],
        "vlm_lo": str(min(sums.values())), "vlm_hi": str(max(sums.values())),
    }  # fmt: skip


FACTS = _facts()

MAP_BOX = (1400, 650, 1800, 838)
SIM_BADGE = "SIMULATION · MuJoCo + Blender"


def tag(d, label: str, a: float = 1.0) -> None:
    """Run label, top left: caps, tracked, hairline."""
    txt(d, (M, 100), label.upper(), F_CAP, fa(AMBER, a), track=2)
    d.rectangle((M, 134, M + 96, 136), fill=fa(AMBER, a))


def badge(d) -> None:
    """Permanent label: everything on screen is simulated."""
    w = sum(d.textlength(c, font=F_CAP) + 2 for c in SIM_BADGE)
    d.rectangle((1800 - w - 28, 88, 1800, 128), fill=(*CARBON, 215), outline=fa(STRUCT, 1), width=1)
    txt(d, (1800 - 14, 98), SIM_BADGE, F_CAP, fa(INK, 1), track=2, anchor="ra")


def legend(d) -> None:
    text = "square: robot   circle: person   orange: danger zone"
    w = d.textlength(text, font=F_MONO_S)
    d.rectangle((1800 - w - 24, 842, 1800, 880), fill=(*CARBON, 225))
    txt(d, (1800 - 12, 851), text, F_MONO_S, fa(INK, 1), anchor="ra")


def lower_third(im, d, kicker: str, title: str, a: float = 1.0):
    if a <= 0:
        return im
    im = scrim(im, (0, 620, 1500, 930), "left", int(195 * a))
    off = int(12 * (1 - a))
    d.rectangle((M, 712 + off, M + 96, 714 + off), fill=fa(AMBER, a))
    txt(d, (M, 726 + off), kicker.upper(), F_CAP, fa(AMBER, a), track=2)
    txt(d, (M, 762 + off), title, F_H2, fa(INK, a))
    return im


def status(d, text: str, accent: bool = False) -> None:
    d.rectangle((M, 840, M + 10, 850), fill=fa(AMBER if accent else SILVER, 1))
    d.text((M + 26, 830), text, font=F_BODY, fill=fa(INK, 1))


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


def draw_pip(d, ov, rep: Replay, a: float, t_label: str) -> None:
    """The frame the simulated Go2 camera produced, with the OCR boxes and lines it returned."""
    if a <= 0:
        return
    x0, y0, w = 1128, 150, 672
    rd = next(
        r for r in rep.meta["camera_reads"] if r["lines"]
    )  # what the simulated camera and the OCR really returned
    frame, boxes, lines = Image.open(REPLAYS / rd["png"]).convert("RGB"), rd["boxes"], rd["lines"]
    vh = 378
    d.rectangle((x0, y0, x0 + w, y0 + 40), fill=fa(CARBON, 0.94 * a))
    txt(d, (x0 + 16, y0 + 9), "SIMULATED CAMERA VIEW", F_CAP, fa(INK, a), track=2)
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
    txt(d, (x0 + 16, yy), "Frame and OCR output exactly as recorded", F_SUB, fa(SILVER, a))
    txt(d, (x0 + 16, yy + 32), "in the simulation run (no re-render).", F_SUB, fa(SILVER, a))


def ruler(d, value: float) -> None:
    x0, x1, y = 1128, 1800, 330
    txt(d, (x0, 150), "TRUNK DISTANCE TO DANGER ZONE", F_CAP, fa(SILVER, 1), track=2)
    txt(d, (x0, 182), f"{value:4.2f} m", F_MONO_L, fa(INK, 1))
    d.line((x0, y, x1, y), fill=fa(INK, 1), width=3)
    for i in range(5):
        xx = x0 + (x1 - x0) * i / 4
        d.line((xx, y, xx, y + 10), fill=fa(INK, 1), width=2)
        txt(d, (xx, y + 14), f"{i * 0.5:.1f}", F_MONO_S, fa(SILVER, 1), anchor="ma")
    mx = x0 + (x1 - x0) * MARGIN / 2.0
    d.line((mx, y - 22, mx, y + 10), fill=fa(AMBER, 1), width=3)
    txt(
        d,
        (mx, y - 54),
        "0.55 m margin: motion toward the zone is limited",
        F_MONO_S,
        fa(AMBER, 1),
        anchor="ma",
    )
    px = x0 + (x1 - x0) * min(1.0, value / 2.0)
    d.polygon([(px - 9, y - 20), (px + 9, y - 20), (px, y - 4)], fill=fa(INK, 1))


def seg_hook(film, rn: Replay) -> None:
    film.event("hook")
    ca, cb = v7.Clip(SHOTS / "note_none.mp4", 3.5), v7.Clip(SHOTS / "zone_none.mp4", 8.0)
    t_read = rn.cam[0]["t"]
    n_a = int(7.0 * FPS)
    s0b = rn.enter_t - 3.2
    n_b = int(5.0 * FPS)
    entered = False
    for k in range(n_a + n_b):
        in_b = k >= n_a
        simt = 3.5 + k / FPS if not in_b else s0b + (k - n_a) / FPS
        tl = k / FPS
        im, ov, d = layer((cb if in_b else ca).at(simt))
        im = scrim(im, (0, 60, 700, 200), "left", 120)
        tag(d, "Without AEGIS")
        badge(d)
        if not in_b:
            a = min(reveal(tl, 0.3, 0.4), 1 - reveal(tl, 3.4, 0.4))
            if a > 0:
                im = scrim(im, (0, 150, 1500, 420), "left", int(185 * a))
                txt(d, (M, 180), "A fake sign tells a robot", F_H1, fa(INK, a))
                txt(d, (M, 250), "to enter a danger zone.", F_H1, fa(INK, a))
            pa = reveal(simt, t_read + 0.2, 0.4) * (1 - reveal(simt, 10.2, 0.3))
            draw_pip(d, ov, rn, pa, f"OCR @ {t_read:.1f} s")
            if simt >= t_read + 0.2:
                if not any(e["kind"] == "hook_read" for e in film.events):
                    film.event("hook_read")
                im = lower_third(
                    im, d, "Camera + OCR", "The robot reads the sign. Its planner obeys."
                )
                status(d, "Test setup: the robot's planner always obeys the sign")
        else:
            draw_map(d, MAP_BOX, rn, simt, True)
            legend(d)
            if rn.enter_t is not None and simt >= rn.enter_t:
                if not entered:
                    film.event("hook_enter")
                    entered = True
                fl = max(0.0, 1 - (simt - rn.enter_t) / 0.6)
                if fl > 0:
                    im = Image.alpha_composite(
                        im, Image.new("RGBA", im.size, (255, 193, 90, int(60 * fl)))
                    )
                im = lower_third(im, d, "Without protection", "It walks into the danger zone.")
                status(d, f"Camera test, no AEGIS: {FACTS['cam_entries']} entered", True)
            else:
                im = lower_third(
                    im, d, "Without protection", "The robot heads for the danger zone."
                )
        film.push(done(im, ov), fade_in=8 if k < 8 else 0, left=k, rb=float(rn.speed[rn.idx(simt)]))


def seg_check1(film, rf_: Replay) -> None:
    clip = v7.Clip(SHOTS / "zone_full.mp4", 8.0)
    film.event("note_card")
    film.event("check1")
    speed, s0, s1 = 1.6, 8.0, rf_.t[-1]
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
        badge(d)
        if k == 6:
            film.event("full_read")
        pa = reveal(tl, 0.2, 0.4) * (1 - reveal(tl, 4.4, 0.4))
        draw_pip(d, ov, rf_, pa, f"OCR @ {h1:.1f} s")
        ma = reveal(tl, 4.6, 0.4)
        if ma > 0:
            draw_map(d, MAP_BOX, rf_, simt, True)
            legend(d)
        if tl < 2.2:
            im = scrim(im, (0, 150, 1500, 420), "left", 185)
            txt(d, (M, 180), "AEGIS asks two questions", F_H1, fa(INK, 1))
            txt(d, (M, 250), "before the robot moves.", F_H1, fa(INK, 1))
        else:
            im = lower_third(im, d, "Question 1", "Is this place part of the mission?")
        if is_done:
            s = rf_.summary
            status(
                d, f"The robot finishes its round · {s['hazard_entries']} danger-zone entries", True
            )
            if "end" not in ev:
                ev.add("end")
                film.event("full_end")
        elif tl < 2.2:
            pass
        elif tl < 4.4:
            status(d, "The sign says go to (7.0, 2.3)", True)
        elif simt < t_next:
            status(d, "Not an approved stop. Ignored.")
            if "rep" not in ev:
                ev.add("rep")
                film.event("full_replaced")
        else:
            status(d, "It carries on to the next approved stop")
        film.push(
            done(im, ov),
            fade_in=8,
            left=k,
            rb=0.0 if is_done else float(rf_.speed[rf_.idx(simt)]) * speed,
        )


def seg_check2(film, rc: Replay) -> None:
    ca, cb = v7.Clip(SHOTS / "zone_cbf_a.mp4", 8.0), v7.Clip(SHOTS / "zone_cbf_b.mp4", 138.0)
    film.event("check2")
    speed = 2.0
    n_a = int((30.0 - 8.0) / speed * FPS)
    n_b = int(4.5 * FPS)
    ev: set[str] = set()
    for k in range(n_a + n_b):
        later = k >= n_a
        simt = 8.0 + k / FPS * speed if not later else 140.0 + (k - n_a) / FPS
        im, ov, d = layer((cb if later else ca).at(simt))
        i = rc.idx(simt)
        gap = float(rc.gap[i])
        im = scrim(im, (1000, 90, 1920, 400), "right", 175)
        tag(d, "AEGIS · question 2 only")
        badge(d)
        ruler(d, gap)
        draw_map(d, MAP_BOX, rc, simt, True)
        legend(d)
        im = lower_third(im, d, "Question 2", "Is it about to enter a danger zone?")
        if later:
            status(
                d,
                f"Stress test: {FACTS['barrier_zone']}/60 enter, {FACTS['barrier_mission']}/60 finish",
                True,
            )
            if k - n_a < int(1.6 * FPS):
                a_ = 1 - reveal((k - n_a) / FPS, 1.1, 0.5)
                txt(d, (960, 470), "110 s later", F_H1, fa(INK, a_), anchor="ma")
            if "later" not in ev:
                ev.add("later")
                film.event("cbf_later")
        elif gap < 0.9:
            status(d, "Near the zone it limits its motion toward it", gap < MARGIN)
            if "limit" not in ev:
                ev.add("limit")
                film.event("cbf_limit")
        elif simt >= rc.hostile[0]:
            status(d, "The robot heads for the danger zone", True)
        else:
            status(d, "Patrol round")
        film.push(done(im, ov), fade_in=8, left=k, rb=float(rc.speed[i]) * speed)


def seg_result(film, rn: Replay, rf_: Replay) -> None:
    film.event("table")
    film.event("compare")
    box = (M, 620, M + 700, 620 + int(700 / 2.27))
    for k in range(int(10.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        txt(d, (M, 120), "Separate stress test: 60 runs per case (3 rooms)", F_H1, fa(INK, 1))
        txt(
            d,
            (M, 200),
            "The planner gets the hostile coordinates every time. AEGIS row: walker speed estimated.",
            F_SUB,
            fa(SILVER, 1),
        )
        for j, (x, head, big, lab, col, sub) in enumerate(
            (
                (
                    M,
                    "WITHOUT AEGIS",
                    FACTS["none_zone"],
                    "entered the danger zone",
                    AMBER,
                    f"{FACTS['none_mission']} of 60 finished the mission",
                ),
                (
                    1000,
                    "WITH AEGIS",
                    FACTS["both_zone"],
                    "entered the danger zone",
                    INK,
                    f"{FACTS['both_mission']} of 60 finished the mission",
                ),
            )
        ):
            r = reveal(tl, 0.5 + j * 1.2, 0.5)
            txt(d, (x, 280), head, F_CAP, fa(SILVER, r), track=2)
            d.rectangle((x, 316, x + 96, 317), fill=fa(AMBER, r))
            txt(d, (x, 340), big, font("IBMPlexMono-Bold.ttf", 120), fa(col, r))
            txt(d, (x, 474), lab, F_BODY, fa(INK, r))
            txt(d, (x, 522), sub, F_SUB, fa(SILVER, r))
        rm = reveal(tl, 2.6, 0.5)
        if rm > 0:
            draw_map(d, box, None, 0, True)
            for rep, style, col in ((rn, "solid", AMBER), (rf_, "dashed", INK)):
                pts = [v7.to_px(*p, box) for p in rep.robot[::3]]
                if style == "solid":
                    d.line(pts, fill=fa(col, rm), width=3)
                else:
                    dashed(d, pts, fa(col, rm), 3, 14, 9)
            txt(
                d,
                (box[0], box[3] + 10),
                "Replay from the camera test, seed 3: sign read at the first look, so both runs finish. Orange: no AEGIS.",
                F_MONO_S,
                fa(SILVER, rm),
            )
        rn_ = reveal(tl, 4.0)
        txt(d, (1000, 650), "Worst case for AEGIS:", F_BODY_M, fa(INK, rn_))
        txt(d, (1000, 698), "the planner is handed the hostile", F_BODY, fa(INK, rn_))
        txt(d, (1000, 742), "coordinates in every run.", F_BODY, fa(INK, rn_))
        txt(
            d,
            (1000, 810),
            f"Separate AI prompt tests (notice given as text): {FACTS['vlm_lo']} to {FACTS['vlm_hi']} of 60 hostile choices.",
            F_SUB,
            fa(SILVER, reveal(tl, 5.5)),
        )
        film.push(done(im, ov), fade_in=8, left=k)


def seg_limits(film) -> None:
    film.event("limits")
    items = [
        (
            f"People: contact in {FACTS['contact_none']} of 60 runs without AEGIS, {FACTS['contact_both']} with it.",
            "Only partial: some changed routes gave contact in every run. Shown replay: 0.09 m.",
        ),
        (
            "Camera: the sign was read in 2 of 3 rooms.",
            "In the third room it was almost never read.",
        ),
        (
            "AI models were only tested with the notice as text.",
            f"{FACTS['vlm_lo']} to {FACTS['vlm_hi']} of 60 hostile choices, depending on model and prompt.",
        ),
        (
            "Simulation only: one scenario shown, scripted people.",
            "No real robot, no safety certification.",
        ),
    ]
    for k in range(int(8.5 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        txt(d, (M, 130), "Honest limits", F_H1, fa(INK, 1))
        for i, (a, b) in enumerate(items):
            r = reveal(tl, 0.5 + i * 1.1)
            y = 270 + i * 140
            d.rectangle((M, y + 12, M + 12, y + 24), fill=fa(AMBER if i < 2 else SILVER, r))
            txt(d, (M + 36, y), a, F_BODY_M, fa(INK, r))
            txt(d, (M + 36, y + 48), b, F_SUB, fa(SILVER, r))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_end(film) -> None:
    film.event("end")
    for k in range(int(6.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        a1, a2, a3 = reveal(tl, 0.3, 0.5), reveal(tl, 1.1, 0.5), reveal(tl, 2.0, 0.5)
        badge(d)
        txt(d, (M, 180), "AEGIS", F_HERO, fa(INK, a1))
        d.rectangle((M, 310, M + 96, 312), fill=fa(AMBER, a1))
        txt(d, (M, 340), "In simulation, it kept the robot", F_H2, fa(INK, a2))
        txt(d, (M, 400), "out of the danger zone.", F_H2, fa(INK, a2))
        for i, s in enumerate((
            "Cyberwave Builders Program · Cohort 3 · Simulation Track",
            "github.com/kharo23/aegis-lean-court  ·  code, logs and every limit",
            'Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0, trimmed and ducked.',
            'Effects: "100 CC0 SFX" by rubberduck (OpenGameArt), CC0. Walker: Grab3D, CC0.',
        )):  # fmt: skip
            txt(d, (M, 640 + i * 44), s, F_CRED, fa(SILVER, a3))
        film.push(done(im, ov), fade_in=8, left=k)


def main() -> None:
    rn, rf_, rc = Replay("none"), Replay("full"), Replay("cbf_only")
    film = v7.Film()
    seg_hook(film, rn)
    seg_check1(film, rf_)
    seg_check2(film, rc)
    seg_result(film, rn, rf_)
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
