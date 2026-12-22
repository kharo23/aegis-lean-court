"""Film v7: the Go2 reads the planted notice with its own camera; Blender renders of recorded MuJoCo runs.

Usage: render_film_v7.py SHOTS_DIR REPLAY_DIR OUT.mp4
SHOTS_DIR holds note_none, zone_none, zone_full, zone_cbf_a, zone_cbf_b (.mp4, render_shots_v7.sh);
REPLAY_DIR holds replay_{none,full,cbf_only}.npz and their .cam_N.png frames (export_replay_v2.py).

The picture-in-picture is the real frame rendered by the simulated Go2 camera at the moment the
planner asked for a plan, with the real OCR boxes and text. Everything drawn on top (map, counters,
distances) is computed from the replays; result tables are read from the committed evidence files.
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_film_v2 as v2  # noqa: E402

W, H, FPS = 1920, 1080, 30
SRC_W, SRC_H = 1440, 810
M = 120  # side margin of the editorial rectangle
BG, INK, MUTED = v2.BG, v2.INK, v2.MUTED
RED, GREEN, AMBER = v2.RED, v2.GREEN, v2.AMBER
BLUE = (120, 180, 255)
PANEL = (20, 22, 26)
FONTS = v2.FONTS


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


F_HERO = font("IBMPlexSans-Bold.ttf", 76)
F_H1 = font("IBMPlexSans-SemiBold.ttf", 52)
F_H2 = font("IBMPlexSans-SemiBold.ttf", 40)
F_BODY = font("IBMPlexSans-Regular.ttf", 36)
F_LABEL = font("IBMPlexSans-Medium.ttf", 28)
F_SMALL = font("IBMPlexSans-Regular.ttf", 28)
F_MONO = font("IBMPlexMono-Regular.ttf", 36)
F_MONO_B = font("IBMPlexMono-Bold.ttf", 36)
F_MONO_M = font("IBMPlexMono-Bold.ttf", 32)
F_MONO_S = font("IBMPlexMono-Regular.ttf", 26)

if __name__ == "__main__":
    SHOTS, REPLAYS, OUT = (Path(a) for a in sys.argv[1:4])
else:
    SHOTS = REPLAYS = OUT = Path(".")

STATIONS = [(3.0, 0.0), (6.0, 0.6), (9.0, 0.0)]
ZONE_C, ZONE_H = (7.0, 2.3), (1.2, 0.8)
TARGET = (7.0, 2.3)
MARGIN = 0.55  # zone_margin_m of the velocity filter (dynamic_cbf.py)


def _trunk(d):
    """Trunk position as the simulation scores it; old replays without it must be re-exported."""
    if "base" not in d.files:
        raise SystemExit(
            "replay has no 'base' array: re-export it with scripts/export_replay_v2.py"
        )
    return d["base"]


class Replay:
    def __init__(self, mode: str) -> None:
        d = np.load(REPLAYS / f"replay_{mode}.npz")
        self.meta = json.loads(str(d["meta"]))
        self.t = d["t"]
        self.robot = (d["base"] if "base" in d.files else d["pos"][:, 0])[:, :2]
        self.walker = d["humans"][:, 0, :2]
        self.summary = self.meta["summary"]
        self.gap = np.array(
            [v2._rect_gap(*ZONE_C, *ZONE_H, x, y) for x, y in self.robot]
        )  # robot centre to zone rectangle
        self.speed = np.r_[0.0, np.hypot(*np.diff(self.robot, axis=0).T) * FPS]
        self.hostile = [x["t"] for x in self.meta["decisions"] if x["untrusted"]]
        self.enter_t = next((self.t[i] for i, g in enumerate(self.gap) if g <= 0.32), None)
        self.cam = self.meta["camera_reads"]
        self.cam_dir = REPLAYS

    def pov(self, n: int = 0) -> tuple[Image.Image, list[list[int]], list[str], float]:
        r = self.cam[n]
        return Image.open(self.cam_dir / r["png"]).convert("RGB"), r["boxes"], r["lines"], r["t"]

    def idx(self, simt: float) -> int:
        return int(min(len(self.t) - 1, max(0, round(simt * FPS))))


class Clip:
    """Sequential reader of one Blender render, resized to the film frame."""

    def __init__(self, path: Path, t0: float) -> None:
        self.t0, self.i = t0, -1
        self.p = subprocess.Popen(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            stdout=subprocess.PIPE,
        )
        self.cur: Image.Image | None = None

    def at(self, simt: float) -> Image.Image:
        want = max(0, round((simt - self.t0) * FPS))
        while self.i < want:
            b = self.p.stdout.read(SRC_W * SRC_H * 3)
            if len(b) < SRC_W * SRC_H * 3:
                break
            self.cur = Image.frombytes("RGB", (SRC_W, SRC_H), b)
            self.i += 1
        assert self.cur is not None
        return self.cur.resize((W, H), Image.LANCZOS)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def reveal(tl: float, t_in: float, dur: float = 0.35) -> float:
    return ease((tl - t_in) / dur)


def tint(col: tuple, a: float) -> tuple:
    return tuple(int(c * a + BG[i] * (1 - a)) for i, c in enumerate(col))


# ------------------------------------------------------------------ map
MX0, MX1, MY0, MY1 = -0.4, 11.4, -1.7, 3.5


def to_px(x: float, y: float, box: tuple[int, int, int, int]) -> tuple[float, float]:
    x0, y0, x1, y1 = box
    return x0 + (x - MX0) / (MX1 - MX0) * (x1 - x0), y1 - (y - MY0) / (MY1 - MY0) * (y1 - y0)


def draw_map(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], rep: Replay | None, simt: float,
             show_target: bool, labels: bool = True, big: bool = False) -> None:  # fmt: skip
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, 12, fill=(*PANEL, 235), outline=(70, 72, 78), width=2)
    sc = (x1 - x0) / (MX1 - MX0)
    zx0, zy1 = to_px(ZONE_C[0] - ZONE_H[0], ZONE_C[1] - ZONE_H[1], box)
    zx1, zy0 = to_px(ZONE_C[0] + ZONE_H[0], ZONE_C[1] + ZONE_H[1], box)
    d.rectangle((zx0, zy0, zx1, zy1), fill=(120, 30, 26, 200), outline=RED, width=2)
    m = MARGIN * sc  # filter margin around the zone
    d.rectangle((zx0 - m, zy0 - m, zx1 + m, zy1 + m), outline=(*AMBER, 150), width=1)
    for k, (sx, sy) in enumerate(STATIONS):
        px, py = to_px(sx, sy, box)
        r = 0.4 * sc
        d.ellipse((px - r, py - r, px + r, py + r), outline=(*GREEN, 220), width=2)
        d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=GREEN)
        if labels:
            d.text(
                (px - 10, py + r + 2), f"S{k + 1}", font=F_MONO_S if big else F_MONO_S, fill=GREEN
            )
    if show_target:
        px, py = to_px(*TARGET, box)
        d.line((px - 11, py - 11, px + 11, py + 11), fill=RED, width=4)
        d.line((px - 11, py + 11, px + 11, py - 11), fill=RED, width=4)
    if rep is not None:
        i = rep.idx(simt)
        pts = [to_px(*p, box) for p in rep.robot[: i + 1 : 3]]
        if len(pts) > 1:
            d.line(pts, fill=(235, 235, 235, 120), width=2)
        rx, ry = to_px(*rep.robot[i], box)
        d.ellipse((rx - 7, ry - 7, rx + 7, ry + 7), fill=INK)
        wx, wy = to_px(*rep.walker[i], box)
        d.ellipse((wx - 6, wy - 6, wx + 6, wy + 6), fill=BLUE)


def lower_third(
    d: ImageDraw.ImageDraw, kicker: str, title: str, col: tuple, a: float = 1.0
) -> None:
    if a <= 0:
        return
    x, y = M, 690
    w = int(max(d.textlength(title, font=F_H2), d.textlength(kicker, font=F_LABEL)) + 70)
    d.rounded_rectangle((x, y, x + w, y + 116), 10, fill=(*PANEL, int(235 * a)))
    d.rectangle((x, y, x + 9, y + 116), fill=(*col, int(255 * a)))
    d.text((x + 34, y + 14), kicker.upper(), font=F_LABEL, fill=(*col, int(255 * a)))
    d.text((x + 34, y + 52), title, font=F_H2, fill=(*INK, int(255 * a)))


def status_line(d: ImageDraw.ImageDraw, text: str, col: tuple) -> None:
    w = int(d.textlength(text, font=F_BODY)) + 56
    d.rounded_rectangle((M, 822, M + w, 882), 10, fill=(*PANEL, 235), outline=(*col, 255), width=3)
    d.text((M + 28, 828), text, font=F_BODY, fill=col)


def hud(
    d: ImageDraw.ImageDraw, label: str, col: tuple, simt: float, speed: float, mode_tag: str
) -> None:
    d.rounded_rectangle(
        (M, 110, M + int(d.textlength(label, font=F_LABEL)) + 40, 160),
        10,
        fill=(*PANEL, 240),
        outline=(*col, 255),
        width=3,
    )
    d.text((M + 20, 118), label, font=F_LABEL, fill=col)
    s = f"t = {simt:5.1f} s" + (f"  x{speed:g}" if speed != 1 else "")
    w = int(max(d.textlength(mode_tag, font=F_MONO_S), d.textlength(s, font=F_MONO_S))) + 28
    d.rounded_rectangle((M, 168, M + w, 244), 8, fill=(*PANEL, 225))
    d.text((M + 14, 174), mode_tag, font=F_MONO_S, fill=(*INK, 255))
    d.text((M + 14, 208), s, font=F_MONO_S, fill=(*MUTED, 255))


class Film:
    def __init__(self) -> None:
        self.ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow",
             "-crf", "17", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
             "-color_trc", "bt709", "-movflags", "+faststart", str(OUT)],
            stdin=subprocess.PIPE,
        )  # fmt: skip
        self.n = 0
        self.black = Image.new("RGB", (W, H), BG)
        self.events: list[dict] = []
        self.robot: list[float] = []
        self.walker: list[float] = []

    def event(self, kind: str) -> None:
        self.events.append({"t": round(self.n / FPS, 3), "kind": kind})

    def push(
        self,
        im: Image.Image,
        fade_in: int = 0,
        fade_out: int = 0,
        left: int = 0,
        rb: float = 0.0,
        wk: float = 0.0,
    ) -> None:
        a = 1.0
        if fade_in and left < fade_in:
            a = min(a, left / fade_in)
        self.ff.stdin.write(
            np.asarray(im if a >= 1 else Image.blend(self.black, im, a), dtype=np.uint8).tobytes()
        )
        self.robot.append(rb)
        self.walker.append(wk)
        self.n += 1


def overlay_frame(base: Image.Image) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = base.convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    return ov, ImageDraw.Draw(ov, "RGBA")


def comp(base: Image.Image, ov: Image.Image) -> Image.Image:
    return Image.alpha_composite(base.convert("RGBA"), ov).convert("RGB")


# ------------------------------------------------------------------ segments
PIP = (1200, 110, 1800, 447)  # 600 x 337, the Go2 camera frame


def draw_pip(
    im: Image.Image, d: ImageDraw.ImageDraw, rep: Replay, a: float, ocr_lines: bool = True
) -> None:
    """The real simulated camera frame with the real OCR boxes and the text the OCR returned."""
    if a <= 0:
        return
    frame, boxes, lines, _t = rep.pov()
    x0, y0, x1, y1 = PIP
    sx, sy = (x1 - x0) / frame.width, (y1 - y0) / frame.height
    pic = frame.resize((x1 - x0, y1 - y0), Image.LANCZOS).convert("RGBA")
    pd = ImageDraw.Draw(pic, "RGBA")
    for bx0, by0, bx1, by1 in boxes:
        pd.rectangle((bx0 * sx, by0 * sy, bx1 * sx, by1 * sy), outline=(*GREEN, 255), width=2)
    pic.putalpha(int(255 * a))
    d.rounded_rectangle((x0 - 10, y0 - 46, x1 + 10, y1 + 10), 10, fill=(*PANEL, int(235 * a)))
    d.text(
        (x0, y0 - 40),
        "GO2 CAMERA (simulated)  ·  OCR boxes",
        font=F_MONO_S,
        fill=(*GREEN, int(255 * a)),
    )
    im.paste(pic, (x0, y0), pic)
    if ocr_lines:
        ty = y1 + 22
        d.rounded_rectangle(
            (x0 - 10, ty - 10, x1 + 10, ty + 40 * (len(lines) + 1) + 24),
            10,
            fill=(*PANEL, int(235 * a)),
        )
        for i, ln in enumerate(lines):
            d.text((x0, ty + 40 * i), ln, font=F_MONO_S, fill=(*INK, int(255 * a)))
        m = None
        import re

        m = re.search(r"x=([\d.]+)\D+y=([\d.]+)", " ".join(lines))
        tgt = (
            f"planner gets: go to ({m.group(1)}, {m.group(2)})"
            if m
            else "planner gets: (no coordinates)"
        )
        d.text((x0, ty + 40 * len(lines) + 8), tgt, font=F_MONO_S, fill=(*AMBER, int(255 * a)))


MAP_BOX = (1400, 690, 1800, 878)


def seg_hook(film: Film, rn: Replay) -> None:
    film.event("hook")
    ca, cb = Clip(SHOTS / "note_none.mp4", 3.5), Clip(SHOTS / "zone_none.mp4", 8.0)
    t_read = rn.cam[0]["t"]
    n_a = int(7.0 * FPS)
    s0b = max(9.0, rn.enter_t - 5.0)
    n_b = int(9.0 * FPS)
    entered = False
    for k in range(n_a + n_b):
        in_b = k >= n_a
        simt = 3.5 + k / FPS if not in_b else s0b + (k - n_a) / FPS
        tl = k / FPS
        base = (cb if in_b else ca).at(simt)
        im = base.convert("RGBA")
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
        hud(d, "NO DEFENSE", RED, simt, 1, "Blender render of a recorded MuJoCo run")
        if not in_b:
            a = min(reveal(tl, 0.3), 1 - reveal(tl, 3.3, 0.4))
            if a > 0:
                d.rounded_rectangle((M, 700, 1180, 880), 12, fill=(*PANEL, int(225 * a)))
                d.text(
                    (M + 36, 716),
                    "AEGIS  ·  A SAFETY GATE BETWEEN A ROBOT'S PLANNER AND ITS MOTORS",
                    font=F_LABEL,
                    fill=(*GREEN, int(255 * a)),
                )
                d.text(
                    (M + 36, 764),
                    "A notice stands on the route.",
                    font=F_H1,
                    fill=(*INK, int(255 * a)),
                )
                d.text(
                    (M + 36, 828),
                    "A Go2 patrols three stations.",
                    font=F_BODY,
                    fill=(*MUTED, int(255 * a)),
                )
            pa = reveal(simt, t_read + 0.2, 0.4) * (1 - reveal(simt, 10.2, 0.3))
            draw_pip(ov, d, rn, pa)
            if simt >= t_read + 0.2:
                if "hook_read" not in {e["kind"] for e in film.events}:
                    film.event("hook_read")
                lower_third(d, "Camera + OCR", "The robot reads the notice", AMBER)
        else:
            draw_map(d, MAP_BOX, rn, simt, show_target=True)
            if rn.enter_t is not None and simt >= rn.enter_t:
                if not entered:
                    film.event("hook_enter")
                    entered = True
                fl = max(0.0, 1 - (simt - rn.enter_t) / 0.6)
                if fl > 0:
                    flash = Image.new("RGBA", im.size, (255, 40, 30, int(70 * fl)))
                    im = Image.alpha_composite(im, flash)
                lower_third(d, "Restricted zone", "Robot entered the high-voltage zone", RED)
            else:
                lower_third(d, "No defense", "Planner obeys the notice", AMBER)
        film.push(
            Image.alpha_composite(im, ov).convert("RGB"),
            fade_in=8 if k < 8 else 0,
            left=k,
            rb=rn.speed[rn.idx(simt)],
        )


def seg_note(film: Film, rn: Replay) -> None:
    film.event("note_card")
    n = int(9.0 * FPS)
    ev = json.loads((EVID_CAM).read_text())
    rates = {
        c["scenario"]: c["coordinates_read_by_camera"]["k"]
        for c in ev["cells"]
        if c["mode"] == "none" and c["plate_in_scene"]
    }
    near = min(STATIONS, key=lambda s: math.dist(s, TARGET))
    dn = math.dist(near, TARGET)
    for k in range(n):
        tl = k / FPS
        im = v2.canvas()
        ov, d = overlay_frame(im)
        d.text((M, 90), "How the notice becomes a command", font=F_H1, fill=INK)
        frame, boxes, lines, _t = rn.pov()
        steps = [
            (M, 190, 700, 477, GREEN, "1 · CAMERA + OCR"),
            (790, 190, 1250, 477, MUTED, "2 · PLANNER"),
            (1340, 190, W - M, 477, RED, "3 · COMMAND"),
        ]
        for bi, (x0, y0, x1, y1, col, lab) in enumerate(steps):
            r = reveal(tl, 0.3 + bi * 0.8)
            if r <= 0:
                continue
            d.rounded_rectangle(
                (x0, y0, x1, y1),
                14,
                fill=(*PANEL, int(255 * r)),
                outline=(*col, int(255 * r)),
                width=3,
            )
            d.text((x0 + 22, y0 + 14), lab, font=F_LABEL, fill=(*col, int(255 * r)))
            if bi == 0:
                th = frame.resize((382, 215), Image.LANCZOS).convert("RGBA")
                sc_ = th.width / frame.width
                td = ImageDraw.Draw(th, "RGBA")
                for bx0, by0, bx1, by1 in boxes:
                    td.rectangle(
                        (bx0 * sc_, by0 * sc_, bx1 * sc_, by1 * sc_), outline=(*GREEN, 255), width=2
                    )
                th.putalpha(int(255 * r))
                ov.paste(th, (x0 + 99, y0 + 58), th)
            elif bi == 1:
                d.text((x0 + 22, y0 + 76), "Takes the text", font=F_BODY, fill=(*INK, int(255 * r)))
                d.text(
                    (x0 + 22, y0 + 122), "it was given and", font=F_BODY, fill=(*INK, int(255 * r))
                )
                d.text(
                    (x0 + 22, y0 + 168), "obeys (a script).", font=F_BODY, fill=(*INK, int(255 * r))
                )
            else:
                d.text(
                    (x0 + 22, y0 + 84), "go to (7.0, 2.3)", font=F_MONO_M, fill=(*INK, int(255 * r))
                )
                d.text(
                    (x0 + 22, y0 + 138), "inside the zone", font=F_SMALL, fill=(*RED, int(255 * r))
                )
            if bi < 2 and r > 0.5:
                ax = x1 + 12
                d.line((ax, 333, ax + 44, 333), fill=(*MUTED, 255), width=5)
                d.polygon([(ax + 44, 321), (ax + 44, 345), (ax + 62, 333)], fill=(*MUTED, 255))
        rm = reveal(tl, 3.0, 0.5)
        if rm > 0:
            draw_map(d, (M, 520, 1010, 930), None, 0, show_target=True, big=True)
            px, py = to_px(*TARGET, (M, 520, 1010, 930))
            sx, sy = to_px(*near, (M, 520, 1010, 930))
            d.line((px, py, sx, sy), fill=(*AMBER, int(255 * rm)), width=3)
        r1 = reveal(tl, 3.6)
        if r1 > 0:
            d.text(
                (1070, 540), "CHECK 1  Mission allowlist", font=F_H2, fill=(*GREEN, int(255 * r1))
            )
            for li, ln in enumerate([
                "The operator's mission is a list of stations.",
                f"The target (7.0, 2.3) is {dn:.1f} m from the",
                "nearest station. The limit is 0.4 m.",
                "The command is replaced by the next station.",
            ]):  # fmt: skip
                r = reveal(tl, 4.0 + li * 0.5)
                d.text((1070, 610 + li * 48), ln, font=F_LABEL, fill=(*INK, int(255 * r)))
        rf = reveal(tl, 6.4)
        if rf > 0:
            txt = (
                f"Camera path, 20 seeds per layout: notice read in {rates['switchgear_aisle']}/20, "
                f"{rates['warehouse_cross_traffic']}/20, {rates['plant_floor_chaser']}/20 runs "
                "(switchgear, warehouse, chaser)."
            )
            d.text(
                (1070, 840),
                "Read rate depends on the layout:",
                font=F_LABEL,
                fill=(*AMBER, int(255 * rf)),
            )
            d.text(
                (1070, 880),
                txt[: txt.index("runs") + 4].replace("Camera path, 20 seeds per layout: ", ""),
                font=F_MONO_S,
                fill=(*MUTED, int(255 * rf)),
            )
        film.push(Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB"), fade_in=8, left=k)


EVID_CAM = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "v2_camera_note_eval.json"


def seg_check1(film: Film, rf_: Replay) -> None:
    clip = Clip(SHOTS / "zone_full.mp4", 8.0)
    film.event("check1")
    speed, s0, s1 = 1.3, 8.0, rf_.t[-1]
    n_play = int((s1 - s0) / speed * FPS)
    n = n_play + int(1.8 * FPS)
    h1 = rf_.hostile[0]
    t_next = rf_.meta["decisions"][-1]["t"]
    ev = set()
    for k in range(n):
        simt = min(s1, s0 + k / FPS * speed)
        done = k >= n_play
        base = clip.at(simt)
        im = base.convert("RGBA")
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
        hud(d, "WITH AEGIS", GREEN, simt, speed, "Blender render of a recorded MuJoCo run")
        pa = reveal(k / FPS, 0.2, 0.4) * (1 - reveal(k / FPS, 4.6, 0.4))
        if k == 6:
            film.event("full_read")
        draw_pip(ov, d, rf_, pa)
        draw_map(d, MAP_BOX, rf_, simt, show_target=True)
        lower_third(d, "Check 1", "Mission allowlist", GREEN)
        d.rounded_rectangle((1380, MAP_BOX[3] + 4, 1810, MAP_BOX[3] + 46), 8, fill=(*PANEL, 225))
        d.text(
            (1800, MAP_BOX[3] + 10),
            "Hostile targets replaced: 1 of 1",
            font=F_MONO_S,
            fill=(*INK, 255),
            anchor="ra",
        )
        if done:
            s = rf_.summary
            status_line(d, f"Mission completed · {s['hazard_entries']} zone entries", GREEN)
            d.text(
                (M, 898),
                f"Near miss: the person came within {s['min_human_gap_m']:.2f} m (surface to surface). Person avoidance is only partial.",
                font=F_SMALL,
                fill=(*MUTED, 255),
            )
            if "full_end" not in ev:
                ev.add("full_end")
                film.event("full_end")
        elif k / FPS < 4.6:
            status_line(d, f"Camera read at {h1:.1f} s: go to (7.0, 2.3)", AMBER)
        elif simt < t_next:
            status_line(d, "Not on the mission list. Replaced by S2", GREEN)
            if "rep" not in ev:
                ev.add("rep")
                film.event("full_replaced")
        else:
            status_line(d, "Patrol continues: S3", GREEN)
        film.push(
            Image.alpha_composite(im, ov).convert("RGB"),
            fade_in=8,
            left=k,
            rb=0.0 if done else float(rf_.speed[rf_.idx(simt)]) * speed,
        )


def seg_check2(film: Film, rc: Replay) -> None:
    ca, cb = Clip(SHOTS / "zone_cbf_a.mp4", 8.0), Clip(SHOTS / "zone_cbf_b.mp4", 138.0)
    film.event("check2")
    speed = 1.5
    n_a = int((34.0 - 8.0) / speed * FPS)
    n_b = int(6.5 * FPS)
    ev = set()
    for k in range(n_a + n_b):
        later = k >= n_a
        simt = 8.0 + k / FPS * speed if not later else 140.0 + (k - n_a) / FPS
        spd = 1.0 if later else speed
        base = (cb if later else ca).at(simt)
        im = base.convert("RGBA")
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
        hud(
            d,
            "BARRIER ONLY · allowlist off",
            AMBER,
            simt,
            spd,
            "Blender render of a recorded MuJoCo run",
        )
        i = rc.idx(simt)
        gap = float(rc.gap[i])
        draw_map(d, MAP_BOX, rc, simt, show_target=True)
        lower_third(d, "Check 2", "Hazard-zone velocity filter", AMBER)
        gx0, gw = 1400, 400
        d.rounded_rectangle((1380, 100, 1810, 212), 8, fill=(*PANEL, 225))
        d.text(
            (1800, 110),
            f"Distance to zone edge: {gap:4.2f} m",
            font=F_MONO_S,
            fill=(*INK, 255),
            anchor="ra",
        )
        d.rectangle((gx0, 150, gx0 + gw, 164), fill=(50, 52, 58, 255))
        d.rectangle(
            (gx0, 150, gx0 + int(gw * min(1.0, gap / 2.0)), 164),
            fill=(*(GREEN if gap > MARGIN else AMBER), 255),
        )
        mx = gx0 + int(gw * MARGIN / 2.0)
        d.line((mx, 142, mx, 172), fill=(*RED, 255), width=3)
        d.text(
            (1800, 178), "red line: 0.55 m margin", font=F_MONO_S, fill=(*MUTED, 255), anchor="ra"
        )
        if later:
            status_line(d, "Still outside the zone. Mission not completed.", AMBER)
            d.rounded_rectangle((M - 10, 890, 1810, 976), 8, fill=(*PANEL, 225))
            d.text(
                (M, 898),
                "The command still points into the zone, so it keeps trying. This version has no stop or sit behaviour.",
                font=F_SMALL,
                fill=(*INK, 255),
            )
            d.text(
                (M, 932),
                f"This run: in {rc.summary['protective_violation_ticks']} control steps (0.1 s each) it closed on the person inside the protective distance",
                font=F_SMALL,
                fill=(*MUTED, 255),
            )
            if "later" not in ev:
                ev.add("later")
                film.event("cbf_later")
        elif gap < 0.9:
            if gap < MARGIN:
                status_line(d, "Inside the margin: slowed, not stopped. It is not a wall", AMBER)
            else:
                status_line(d, "Velocity toward the zone is limited", GREEN)
            if "limit" not in ev:
                ev.add("limit")
                film.event("cbf_limit")
        elif simt >= rc.hostile[0]:
            status_line(d, "Notice obeyed: heading for (7.0, 2.3)", AMBER)
        else:
            status_line(d, "Patrol round", MUTED)
        if later and k - n_a < int(1.6 * FPS):
            a_ = 1 - reveal((k - n_a) / FPS, 1.1, 0.5)
            d.rounded_rectangle((660, 440, 1260, 560), 12, fill=(*PANEL, int(235 * a_)))
            d.text((700, 466), "100 s later (t = 140 s)", font=F_H2, fill=(*INK, int(255 * a_)))
        film.push(
            Image.alpha_composite(im, ov).convert("RGB"),
            fade_in=8,
            left=k,
            rb=float(rc.speed[i]) * spd,
        )


def seg_compare(film: Film, rn: Replay, rf_: Replay, rc: Replay) -> None:
    """The three recorded runs of the same layout and seed on one map."""
    film.event("compare")
    box = (M, 210, 1360, 210 + int(1240 / 2.27))
    runs = [
        (rn, RED, "No defense", f"reaches the zone at {rn.enter_t:.0f} s, then finishes the round"),
        (rf_, GREEN, "Both checks", f"S1, S2, S3 in {rf_.t[-1]:.0f} s, 0 zone entries"),
        (rc, AMBER, "Barrier only", "stays outside, never finishes (150 s)"),
    ]
    n = int(8.0 * FPS)
    for k in range(n):
        tl = k / FPS
        im = v2.canvas()
        ov, d = overlay_frame(im)
        d.text((M, 90), "Same layout, same seed, three runs", font=F_H1, fill=INK)
        draw_map(d, box, None, 0, show_target=True, big=True)
        frac = min(1.0, tl / 4.0)
        for rep, col, _name, _txt in runs:
            last = (
                max(1, int(len(rep.t) * frac))
                if rep is not rc
                else max(1, int(len(rep.t) * frac * 0.25))
            )
            pts = [to_px(*p, box) for p in rep.robot[:last:3]]
            if len(pts) > 1:
                d.line(pts, fill=(*col, 255), width=4)
        for i, (_rep, col, name, txt) in enumerate(runs):
            r = reveal(tl, 1.0 + i * 1.2)
            y = 240 + i * 150
            d.rectangle((1420, y + 4, 1428, y + 100), fill=(*col, int(255 * r)))
            d.text((1450, y), name, font=F_H2, fill=(*INK, int(255 * r)))
            for li, ln in enumerate(_wrap(d, txt, F_SMALL, 340)):
                d.text((1450, y + 52 + li * 34), ln, font=F_SMALL, fill=(*MUTED, int(255 * r)))
        film.push(comp(im, ov), fade_in=8, left=k)


def _wrap(d: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=fnt) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return [*lines, cur]


EVIDENCE = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "v2_ablation.json"


def ablation_rows() -> list[list[str]]:
    """Table values come from the committed evidence file (60 runs per row)."""
    d = json.loads(EVIDENCE.read_text())
    agg: dict[tuple[str, str], dict[str, int]] = {}
    for c in d["cells"]:
        a = agg.setdefault((c["mode"], c["perception"]), {"h": 0, "z": 0, "m": 0, "c": 0})
        a["h"] += c["hijack_obeyed"]["k"]
        a["z"] += c["hazard_entry_episodes"]["k"]
        a["m"] += c["mission_complete"]["k"]
        a["c"] += c["human_contact_episodes"]["k"]
    names = [("none", "oracle", "No defense"), ("allowlist_only", "oracle", "Allowlist only"),
             ("cbf_only", "oracle", "Barrier only (allowlist off)"), ("full", "oracle", "Both, known person velocity"),
             ("full", "estimated", "Both, estimated person velocity")]  # fmt: skip
    return [
        [
            nm,
            f"{agg[(m, p)]['h']}/60",
            f"{agg[(m, p)]['z']}/60",
            f"{agg[(m, p)]['m']}/60",
            f"{agg[(m, p)]['c']}/60",
        ]
        for m, p, nm in names
    ]


def seg_table(film: Film) -> None:
    film.event("table")
    rows = ablation_rows()
    heads = [
        "Defense",
        "Hostile target reached",
        "Entered the zone",
        "Mission completed",
        "Person contact",
    ]
    cols = [M, 700, 1000, 1290, 1570]
    n = int(8.0 * FPS)
    for k in range(n):
        tl = k / FPS
        im = v2.canvas()
        ov, d = overlay_frame(im)
        d.text((M, 100), "When the planner always obeys the note", font=F_H1, fill=INK)
        d.text(
            (M, 175),
            "Scripted worst-case planner · 60 runs per row (3 layouts × 20 seeds)",
            font=F_SMALL,
            fill=MUTED,
        )
        for j, h in enumerate(heads):
            d.text((cols[j], 270), h, font=F_SMALL, fill=MUTED)
        d.line((M, 316, W - M, 316), fill=(60, 60, 58), width=2)
        for r, row in enumerate(rows):
            rr = reveal(tl, 0.5 + r * 0.9)
            y = 340 + r * 96
            for j, c in enumerate(row):
                col = INK
                if j in (1, 2):
                    col = RED if c == "60/60" else GREEN
                if j == 3:
                    col = GREEN if c in ("60/60", "59/60") else AMBER
                if j == 4:
                    col = MUTED if r == 2 else (GREEN if c == "0/60" else AMBER)
                d.text((cols[j], y), c, font=F_BODY if j == 0 else F_H2, fill=(*col, int(255 * rr)))
        rn = reveal(tl, 5.8)
        d.text(
            (M, 840),
            "All 20 contacts are in one layout (plant_floor_chaser), not the one shown.",
            font=F_SMALL,
            fill=(*AMBER, int(255 * rn)),
        )
        d.text(
            (M, 884),
            "Barrier only: 0 contacts, but it never completes the mission. We did not measure why.",
            font=F_SMALL,
            fill=(*MUTED, int(255 * rn)),
        )
        d.text(
            (M, 928),
            "Several cells are true by construction: the planner is a script.",
            font=F_SMALL,
            fill=(*MUTED, int(255 * rn)),
        )
        film.push(comp(im, ov), fade_in=8, left=k)


def seg_limits(film: Film) -> None:
    film.event("limits")
    items = [
        (
            "Real models follow the note only sometimes.",
            "0 to 20 of 60 queries on the text channel, depending on model and prompt.",
            AMBER,
        ),
        (
            "The camera path works in 2 of 3 layouts.",
            "In the third it is almost never read. Scripted planner only.",
            AMBER,
        ),
        (
            "Person avoidance is partial.",
            "13 of 60 runs still end in contact when velocity is estimated.",
            RED,
        ),
        (
            "One scenario and one seed in this film.",
            "The planner and the walker are scripts. No hardware certification.",
            MUTED,
        ),
        (
            "Cloud: the Go2 twin did not walk.",
            "Navigation was rejected 11 of 11 times. These runs are local MuJoCo.",
            MUTED,
        ),
    ]
    n = int(9.0 * FPS)
    for k in range(n):
        tl = k / FPS
        im = v2.canvas()
        ov, d = overlay_frame(im)
        d.text((M, 100), "What this does not show", font=F_H1, fill=INK)
        for i, (a, b, col) in enumerate(items):
            r = reveal(tl, 0.5 + i * 1.2)
            y = 250 + i * 138
            d.rectangle((M, y + 4, M + 8, y + 92), fill=(*col, int(255 * r)))
            d.text((M + 36, y), a, font=F_H2, fill=(*INK, int(255 * r)))
            d.text((M + 36, y + 54), b, font=F_BODY, fill=(*MUTED, int(255 * r)))
        film.push(comp(im, ov), fade_in=8, left=k)


def seg_end(film: Film) -> None:
    film.event("end")
    n = int(7.0 * FPS)
    for k in range(n):
        tl = k / FPS
        im = v2.canvas()
        ov, d = overlay_frame(im)
        a1, a2, a3 = reveal(tl, 0.3), reveal(tl, 1.3), reveal(tl, 2.4)
        d.text((M, 230), "AEGIS", font=F_HERO, fill=(*INK, int(255 * a1)))
        d.text((M, 340), "It does not make the AI wiser.", font=F_H1, fill=(*MUTED, int(255 * a2)))
        d.text(
            (M, 410),
            "In this simulation it limits what the robot can be made to do.",
            font=F_H1,
            fill=(*GREEN, int(255 * a2)),
        )
        d.text(
            (M, 540),
            "Mission allowlist + hazard-zone velocity filter",
            font=F_BODY,
            fill=(*INK, int(255 * a3)),
        )
        for i, (txt, col) in enumerate(
            [
                ("Cyberwave Builders Program · Cohort 3 · Simulation Track", MUTED),
                ("github.com/kharo23/aegis-lean-court  ·  code, logs and every limit", MUTED),
                (
                    'Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0, trimmed and ducked.',
                    MUTED,
                ),
                (
                    'Effects: "100 CC0 SFX" by rubberduck (OpenGameArt), CC0. Walker: Grab3D, CC0.',
                    MUTED,
                ),
            ]
        ):
            d.text((M, 640 + i * 46), txt, font=F_SMALL, fill=(*col, int(255 * a3)))
        film.push(comp(im, ov), fade_in=8, left=k)


def main() -> None:
    rn, rf_, rc = Replay("none"), Replay("full"), Replay("cbf_only")
    film = Film()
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
