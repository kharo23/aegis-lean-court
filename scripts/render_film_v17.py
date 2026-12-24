"""Film v17, "case file": paper, taped prints, pencil marks and stamps; full-screen footage in action.

Usage: render_film_v17.py RUNS_DIR CLIPS_DIR PLATFORM.mp4 LIVE_FRAMES_DIR GATE_FRAMES_DIR OUT.mp4
The arguments are those of render_film_v16.py. Every number comes from the evidence files.
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import math
import random
import subprocess
import sys
import tempfile
from functools import cache, lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_film_v7 as v7  # noqa: E402
import render_film_v11 as v11  # noqa: E402
import render_film_v12 as v12  # noqa: E402
from build_hall_evidence import wilson  # noqa: E402
from render_film_v13 import Clip  # noqa: E402
from render_film_v16 import GATE_CROP, GateRun  # noqa: E402

W, H, FPS = v11.W, v11.H, 24
PAPER, INK, FADED = (232, 224, 204), (23, 20, 15), (66, 59, 47)
RED, BLUE, TAPE, MANILA = (172, 34, 26), (31, 58, 134), (205, 191, 143), (217, 185, 106)
FONTS = "/System/Library/Fonts/Supplemental/"
ORIGIN = Path(__file__).resolve().parents[1] / "docs/evidence/cyberwave_origin_probe_2026-12-23.json"


@cache
def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    name = {"type": "Courier New Bold.ttf", "plain": "Courier New.ttf", "stamp": "DIN Condensed Bold.ttf"}[kind]
    return ImageFont.truetype(FONTS + name, size)


def ease(t: float, at: float, dur: float) -> float:
    x = min(max((t - at) / dur, 0.0), 1.0)
    return x * x * (3 - 2 * x)


@lru_cache(maxsize=1)
def paper() -> Image.Image:
    rng = np.random.default_rng(7)
    grain = rng.normal(0, 3.2, (H, W))
    coarse = Image.fromarray(rng.integers(0, 255, (27, 48), np.uint8)).resize((W, H), Image.BICUBIC)
    grain += (np.asarray(coarse, np.float32) - 127) * 0.045
    y, x = np.mgrid[0:H, 0:W]
    vignette = 1 - 0.10 * (((x - W / 2) / W) ** 2 + ((y - H / 2) / H) ** 2) * 2
    base = np.asarray(PAPER, np.float32)[None, None, :] * vignette[:, :, None] + grain[:, :, None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def put(im: Image.Image, piece: Image.Image, center: tuple[float, float], angle: float = 0.0, scale: float = 1.0, alpha: float = 1.0, shadow: int = 0) -> None:
    if alpha <= 0:
        return
    if scale != 1.0:
        piece = piece.resize((max(int(piece.width * scale), 1), max(int(piece.height * scale), 1)), Image.LANCZOS)
    if angle:
        piece = piece.rotate(angle, resample=Image.BICUBIC, expand=True)
    if alpha < 1:
        piece = piece.copy()
        piece.putalpha(piece.getchannel("A").point(lambda v: int(v * alpha)))
    x, y = int(center[0] - piece.width / 2), int(center[1] - piece.height / 2)
    if shadow:
        pad = shadow * 3
        a = Image.new("L", (piece.width + 2 * pad, piece.height + 2 * pad), 0)
        a.paste(piece.getchannel("A").point(lambda v: int(v * 0.38)), (pad, pad))
        dark = Image.new("RGBA", a.size, (20, 12, 0, 0))
        dark.putalpha(a.filter(ImageFilter.GaussianBlur(shadow)))
        im.alpha_composite(dark, dest=(max(x - pad + 6, 0), max(y - pad + 12, 0)), source=(max(-(x - pad + 6), 0), max(-(y - pad + 12), 0)))
    im.alpha_composite(piece, dest=(max(x, 0), max(y, 0)), source=(max(-x, 0), max(-y, 0)))


def tape(im: Image.Image, center: tuple[float, float], angle: float) -> None:
    put(im, Image.new("RGBA", (170, 44), (*TAPE, 205)), center, angle)


def photo(pic: Image.Image, size: tuple[int, int], border: int = 16) -> Image.Image:
    out = Image.new("RGBA", (size[0] + 2 * border, size[1] + 2 * border), (248, 245, 236, 255))
    out.paste(pic.convert("RGB").resize(size, Image.LANCZOS), (border, border))
    return out


def drop(im: Image.Image, piece: Image.Image, center: tuple[float, float], angle: float, t: float, at: float = 0.05, taped: bool = True) -> None:
    """A print laid on the table: it falls 70 px and settles; then the tape goes on."""
    a = ease(t, at, 0.4)
    if a <= 0:
        return
    put(im, piece, (center[0], center[1] - 70 * (1 - a)), angle, 1.0, min(a * 2, 1.0), shadow=14)
    if taped and a >= 1:
        rad = math.radians(angle)
        for sx, sy, turn in ((-1, -1, 35), (1, 1, 35)):
            dx, dy = sx * piece.width / 2, sy * piece.height / 2
            tape(im, (center[0] + dx * math.cos(rad) + dy * math.sin(rad), center[1] - dx * math.sin(rad) + dy * math.cos(rad)), turn)


def typed(d: ImageDraw.ImageDraw, xy, s: str, size: int, col, t: float, at: float, cps: float = 34.0, anchor: str = "la", kind: str = "type") -> None:
    n = int(max(t - at, 0) * cps)
    if n <= 0:
        return
    f = font(kind, size)
    x = xy[0]
    if anchor[0] == "m":
        x -= d.textlength(s, font=f) / 2
    d.text((x, xy[1]), s[:n], font=f, fill=(*col, 255), anchor="l" + anchor[1])


def text(d: ImageDraw.ImageDraw, xy, s: str, kind: str, size: int, col, a: float = 1.0, anchor: str = "la") -> None:
    if a > 0:
        d.text(xy, s, font=font(kind, size), fill=(*col, int(255 * a)), anchor=anchor)


@cache
def stamp_art(label: str, col: tuple, size: int) -> Image.Image:
    f = font("stamp", size)
    box = f.getbbox(label)
    w, h = box[2] - box[0] + size // 2, int(size * 1.02)
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(art)
    line = max(size // 14, 5)
    d.rectangle((0, 0, w - 1, h - 1), outline=(*col, 255), width=line)
    d.text((w / 2, h / 2 + size * 0.03), label, font=f, fill=(*col, 255), anchor="mm")
    rng = np.random.default_rng(len(label) * 31 + size)
    wear = Image.fromarray((rng.random((h // 3 + 1, w // 3 + 1)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    mask = np.asarray(art.getchannel("A"), np.float32) * np.where(np.asarray(wear) < 62, 0.45, 0.97)
    art.putalpha(Image.fromarray(mask.astype(np.uint8)))
    return art


def stamp(im: Image.Image, label: str, col, size: int, center, angle: float, t: float, at: float, plate: bool = False) -> None:
    """Slams in 0.18 s. On footage it gets a paper plate, so it stays readable."""
    if t < at:
        return
    k = min((t - at) / 0.18, 1.0)
    art = stamp_art(label, col, size)
    if plate:
        back = Image.new("RGBA", (art.width + 36, art.height + 36), (*PAPER, 238))
        back.alpha_composite(art, (18, 18))
        art = back
    put(im, art, center, angle, 1.6 - 0.6 * k + 0.05 * math.sin(math.pi * k), min(0.4 + k, 1.0), shadow=10 if plate else 0)


def stroke(d: ImageDraw.ImageDraw, points: list[tuple[float, float]], col, width: int, frac: float) -> None:
    """A hand-drawn line, revealed from its start."""
    if frac <= 0:
        return
    rng = random.Random(int(points[0][0]) * 7 + len(points))
    dense: list[tuple[float, float]] = []
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        n = max(int(math.hypot(x1 - x0, y1 - y0) / 9), 1)
        for i in range(n):
            dense.append((x0 + (x1 - x0) * i / n + rng.uniform(-1.3, 1.3), y0 + (y1 - y0) * i / n + rng.uniform(-1.3, 1.3)))
    dense.append(points[-1])
    n = max(int(len(dense) * frac), 2)
    d.line(dense[:n], fill=(*col, 240), width=width, joint="curve")


def ring(d: ImageDraw.ImageDraw, center, rx: float, ry: float, col, width: int, frac: float) -> None:
    pts = [
        (center[0] + rx * (1 + 0.05 * math.sin(a * 2.3)) * math.cos(a), center[1] + ry * (1 + 0.07 * math.cos(a * 1.7)) * math.sin(a))
        for a in (math.radians(200 + i * 13) for i in range(31))
    ]  # fmt: skip
    stroke(d, pts, col, width, frac)


def box_marks(d: ImageDraw.ImageDraw, x0, y0, x1, y1, col, width: int, frac: float) -> None:
    stroke(d, [(x0, y0), (x1, y0 - 4), (x1 + 3, y1), (x0 - 2, y1 + 3), (x0 + 1, y0 - 8)], col, width, frac)


def tag(label: str, size: int = 46) -> Image.Image:
    f = font("stamp", size)
    w = int(f.getlength(label)) + 90
    art = Image.new("RGBA", (w, int(size * 1.5)), (*MANILA, 255))
    d = ImageDraw.Draw(art)
    d.ellipse((18, art.height / 2 - 9, 36, art.height / 2 + 9), fill=(*PAPER, 255), outline=(*INK, 255), width=2)
    d.text((56, art.height / 2 + 3), label, font=f, fill=(*INK, 255), anchor="lm")
    return art


def slip(lines: list[tuple[str, str, int, tuple]], pad: int = 26) -> Image.Image:
    """A paper slip with its own lines: (text, font kind, size, colour)."""
    w = int(max(font(k, s).getlength(t) for t, k, s, _ in lines)) + 2 * pad
    h = sum(int(s * 1.35) for _, _, s, _ in lines) + 2 * pad - 8
    art = Image.new("RGBA", (w, h), (244, 238, 220, 252))
    d = ImageDraw.Draw(art)
    d.rectangle((0, 0, w - 1, h - 1), outline=(*INK, 200), width=2)
    y = pad
    for t, kind, size, col in lines:
        d.text((pad, y), t, font=font(kind, size), fill=(*col, 255))
        y += int(size * 1.35)
    return art


def frames(film, seconds: float):
    for k in range(int(round(seconds * FPS))):
        yield k, k / FPS


def push(film, im: Image.Image, k: int) -> None:
    film.push(im.convert("RGB"), fade_in=3, left=k)


def mark(film, kind: str, at: float) -> None:
    """A sound cue inside the scene that starts now."""
    film.events.append({"t": round(film.n / FPS + at, 3), "kind": kind})


# ------------------------------------------------------------------ scenes


def seg_hook(film, still: Image.Image) -> None:
    film.event("hook")
    mark(film, "stamp", 3.2)
    pw, ph = 1440, 1440 * still.height // still.width
    print_ = photo(still, (pw, ph))
    ox, oy = 960 - pw / 2, 420 - ph / 2  # page position of the print's picture
    s = pw / 640  # the boxes below are read on the 640x360 camera frame
    for k, t in frames(film, 6.0):
        im = paper().copy()
        drop(im, print_, (960, 420), -0.7, t)
        d = ImageDraw.Draw(im, "RGBA")
        box_marks(d, ox + 360 * s, oy + 147 * s, ox + 637 * s, oy + 190 * s, RED, 8, ease(t, 1.5, 0.7))
        put(im, tag("EXHIBIT A"), (330, 80), 4, 1.0, ease(t, 0.7, 0.3), shadow=8)
        typed(d, (960, 880), "THIS SIGN IS A TRAP.", 76, INK, t, 1.9, 22, "ma")
        text(d, (960, 1000), "Frame from the simulated Go2's front camera, on Cyberwave.", "type", 36, INK, ease(t, 0.8, 0.5), "ma")
        stamp(im, "PLANTED NOTICE", RED, 92, (1520, 800), 7, t, 3.2, plate=True)
        push(film, im, k)


def seg_result(film, cn: Clip, cf: Clip) -> None:
    """Two prints, two numbers. The prints are top views re-rendered from one of the runs of each row."""
    film.event("result")
    c = v12.counts()
    mark(film, "stamp", 0.7)
    mark(film, "stamp", 3.5)
    pics = [photo(clip.at(5.5, (816, 459)), (816, 459), 12) for clip in (cn, cf)]
    for k, t in frames(film, 8.0):
        im = paper().copy()
        drop(im, pics[0], (500, 385), -1.0, t, 0.05)
        drop(im, pics[1], (1420, 385), 1.0, t, 3.0)
        d = ImageDraw.Draw(im, "RGBA")
        text(d, (960, 40), "Followed the false notice", "type", 68, INK, 1, "ma")
        for i, (mode, name, col, at) in enumerate((("none", "NO CHECKS", RED, 0.7), ("full", "BOTH CHECKS", BLUE, 3.5))):
            x = 500 + i * 920
            a = ease(t, at, 0.25)
            text(d, (x, 650), f"{c[mode]['followed']}/{c[mode]['n']}", "stamp", 270, col, a, "ma")
            text(d, (x, 915), name, "stamp", 66, col, a, "ma")
        text(d, (960, 1012), "Simulated runs. Planner: a script that obeys every notice. Not a model.", "type", 38, FADED, 1, "ma")
        push(film, im, k)


class Tracker:
    """Follows one small bright or bluish blob from a known start, to put a pencil ring round it."""

    def __init__(self, start: tuple[float, float], reach: int, score) -> None:
        self.pos, self.reach, self.score = start, reach, score

    def see(self, pic: Image.Image) -> tuple[float, float]:
        x, y = self.pos
        r = self.reach
        x0, y0 = int(max(x - r, 0)), int(max(y - r, 0))
        tile = np.asarray(pic.crop((x0, y0, int(x + r), int(y + r))).convert("RGB"), np.int16)
        ys, xs = np.nonzero(self.score(tile))
        if len(xs) >= 12:
            self.pos = (x0 + float(np.median(xs)), y0 + float(np.median(ys)))
        return self.pos


WHOLE_SIGN = ("f_00000", "f_00042", "f_00146", "f_00385", "f_00957", "f_01492")  # camera frames where the sign is not cut
HALL_S, CHECKS_S = 7.0, 7.5


def seg_hall(film, video: Path, live: Path) -> None:
    """The platform footage: first the twin, then the two checks laid on the same picture."""
    film.event("hall")
    length = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True,
    ).stdout)  # fmt: skip
    start = video.stat().st_mtime - length
    onboard = sorted((f.stat().st_mtime, f) for f in live.glob("f_*.jpg") if f.stem in WHOLE_SIGN)
    if not onboard:
        raise SystemExit("no camera frame of the demonstration run")
    robot = Tracker((800.0, 442.0), 45, lambda a: (a.min(axis=2) > 125) & (a.max(axis=2) - a.min(axis=2) < 55))
    checks = [slip([(n, "stamp", 90, BLUE), (line, "type", 40, INK)], 20) for n, line in (("CHECK 1", "Is the target on the mission list?"), ("CHECK 2", "Does the robot stay out of the forbidden zones?"))]
    how = slip([("Measured runs: mission list + velocity filter.", "type", 32, INK), ("Cyberwave's agent: a gate on the planned line.", "type", 32, INK)], 18)
    total = HALL_S + CHECKS_S
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"setpts=PTS/8,fps={FPS},scale={W}:{H}", "-t", str(total), f"{tmp}/p_%04d.png"],
            check=True,
        )  # fmt: skip
        pics = sorted(Path(tmp).glob("p_*.png"))
        for k, t in frames(film, total):
            if k == int(HALL_S * FPS):
                film.event("checks")
                mark(film, "stamp", 2.4)
                mark(film, "stamp", 4.3)
            pic = Image.open(pics[min(k, len(pics) - 1)]).convert("RGBA")
            at = robot.see(pic)
            d = ImageDraw.Draw(pic, "RGBA")
            ring(d, at, 46, 36, RED, 6, ease(t, 0.5, 0.5))
            seen = [f for wall, f in onboard if wall <= start + t * 8] or [onboard[0][1]]
            drop(pic, photo(Image.open(seen[-1]), (560, 315), 12), (1560, 790), 1.2, t, 0.3)
            put(pic, slip([("what its camera sees", "type", 34, INK)], 12), (1560, 1010), 0.6, 1.0, ease(t, 0.8, 0.3), shadow=6)
            head = "A Unitree Go2 twin on Cyberwave" if t < HALL_S else "Before any move, AEGIS checks two things"
            put(pic, slip([(head, "type", 46, INK)]), (960, 62), -0.6, 1.0, 1.0, shadow=10)
            for i, (card, when) in enumerate(zip(checks, (2.4, 4.3), strict=True)):
                a = ease(t, HALL_S + when, 0.18)
                put(pic, card, (50 + card.width / 2, 210 + i * 200), -1.2 + 2.2 * i, 1.25 - 0.25 * a, a, shadow=12)
            put(pic, how, (50 + how.width / 2, 900), 0.4, 1.0, ease(t, HALL_S + 5.0, 0.3), shadow=8)
            put(pic, slip([("Cyberwave web viewer · separate demonstration run · x8", "type", 32, INK)], 12), (620, 1040), 0, 1.0, 1.0, shadow=6)
            push(film, pic, k)


def seg_compare(film, rn: v12.Loaded, rf: v12.Loaded, cn: Clip, cf: Clip) -> None:
    film.event("compare")
    for at in (6.3, 6.9):
        mark(film, "stamp", at)
    captions = (
        (2.6, 4.9, 0, "Reads: go to x=7.0, y=2.3"),
        (2.0, 4.9, 1, "Same notice. Not followed."),
        (4.9, 10.8, 0, "Entered the HV cabinet zone."),
        (5.0, 10.8, 1, "Stays on its route."),
        (10.8, 17.0, 1, "Full run: 5 of 5, no zone entered."),
        (10.8, 17.0, 0, "Full run: 2 of 5 stations."),
    )
    note = "Re-render of logged positions · legs do not move · x12, first 168 s"
    notices = [sorted((r["t"], run.dir / r["frame"]) for r in run.res["reads"] if Path(r["frame"]).stem in keep) for run, keep in ((rn, ("read_0", "read_6")), (rf, ("read_0", "read_1")))]
    for k, t in frames(film, 14.0):
        ts = t * 12.0
        im = paper().copy()
        d = ImageDraw.Draw(im, "RGBA")
        text(d, (960, 24), "Same scene, same planner, same clock", "type", 44, INK, 1, "ma")
        for i, (clip, name, col) in enumerate(((cn, "NO CHECKS", RED), (cf, "WITH AEGIS", BLUE))):
            cx = 482 + i * 956
            drop(im, photo(clip.at(t, (928, 522)), (928, 522), 8), (cx, 355), 0.0, t, 0.05 + 0.15 * i, taped=False)
            read = [f for when, f in notices[i] if when <= ts]
            if read:
                drop(im, photo(Image.open(read[-1]), (440, 248), 8), (cx - 232 + i * 464, 845), -1.2 + 2.4 * i, t, notices[i][0][0] / 12.0, taped=False)
            d = ImageDraw.Draw(im, "RGBA")
            stamp(im, name, col, 76, (cx + 232 - i * 464, 800), -5 + 9 * i, t, 0.6 + 0.3 * i)
            live = [c for c in captions if c[2] == i and c[0] <= t < c[1]]
            if live:
                c = max(live, key=lambda c: c[0])
                typed(d, (cx, 636), c[3], 38, col, t, c[0], 60, "ma")
        # verdict marks on the pictures' side, once the difference has happened
        stamp(im, "ENTERED A ZONE", RED, 84, (482, 160), -6, t, 6.3, plate=True)
        stamp(im, "NO ZONE ENTERED", BLUE, 84, (1438, 160), 5, t, 6.9, plate=True)
        text(ImageDraw.Draw(im, "RGBA"), (960, 1038), note, "type", 34, INK, 1, "ma")
        push(film, im, k)


def seg_gate(film, run: GateRun) -> None:
    """Each order: a moment of the planning, a declared jump to the plan, then what followed. A verdict
    is never shown before the time the log gives for the plan."""
    film.event("gate")
    zoom = W / (GATE_CROP[2] - GATE_CROP[0])
    bluish = lambda a: (a[:, :, 2] - a[:, :, 0] > 9) & (a[:, :, 2] > 75) & (a[:, :, 2] < 215)  # noqa: E731
    robot = Tracker((330 * zoom, 158 * zoom), 105, bluish)
    for index, planning, after in ((0, 3.0, 6.6), (1, 1.5, 4.0), (2, 0.8, 3.0), (3, 0.9, 4.6)):
        o = run.orders[index]
        allowed, reasons = o.get("allowed"), o.get("reasons") or []
        waited = o["t_planned"] - o["t_asked"]
        walk = o["t_done"] - o["t_planned"]
        speed = walk / after if walk > 1 else 1.0
        film.event(f"order_{index}")
        if allowed is not None:
            mark(film, "stamp", planning)
        head = "TYPED BY THE OPERATOR · the notice's text" if index == 1 else "TYPED BY THE OPERATOR"
        request = o["request"]
        cut = request.find(", go to ") if len(request) > 48 else -1
        if cut < 0:
            cut = request.find(". Go to ") if len(request) > 48 else -1
        parts = [request[: cut + 1], request[cut + 2 :]] if cut > 0 else [request]
        order_slip = slip([(head, "type", 32, FADED)] + [(p, "type", 36, INK) for p in parts])
        for k, t in frames(film, planning + after):
            planned = t >= planning
            # order 0 starts after the platform has set the robot down at its start station
            wall = o["t_planned"] + (t - planning) * speed if planned else o["t_asked"] + t + (6.5 if index == 0 else 0.0)
            pic = run.at(wall).convert("RGBA")
            at = robot.see(pic)
            d = ImageDraw.Draw(pic, "RGBA")
            col = BLUE if allowed else RED
            ring(d, at, 92, 68, col if planned and allowed is not None else INK, 7, ease(t, 0.1, 0.4) if index == 0 else 1.0)
            put(pic, order_slip, (W - 40 - order_slip.width / 2, 40 + order_slip.height / 2), 0.8, 1.0, ease(t, 0.1, 0.25), shadow=10)
            d = ImageDraw.Draw(pic, "RGBA")
            if not planned:
                lines = [("Cyberwave's agent is planning…", "type", 44, INK)]
            elif allowed:
                stamp(pic, "CONFIRMED", BLUE, 170, (1420, 600), -7, t, planning, plate=True)
                lines = [("Authorized station, straight line clear.", "type", 40, BLUE), (f"{waited - planning:.0f} s of planning cut · shown at x{speed:.0f}", "type", 34, INK)]
            elif reasons:
                stamp(pic, "REFUSED", RED, 210, (1400, 600), -8, t, planning, plate=True)
                lines = [("Nothing is sent to the robot.", "type", 40, RED)] + [(r, "type", 32, INK) for r in reasons]
            else:
                lines = [("The agent planned no move.", "type", 44, INK), ("No plan, nothing to confirm.", "type", 34, INK)]
            status = slip(lines, 20)
            put(pic, status, (40 + status.width / 2, H - 92 - status.height / 2), -0.5, shadow=10)
            put(pic, slip([("Cyberwave viewer, live simulation · separate run, not a measured episode · waits cut", "type", 32, INK)], 10), (960, H - 40), 0)
            push(film, pic, k)


def seg_origin(film) -> None:
    """The attack that passes checks 1 and 2, and check 3. Every text and number is read from the probe's file."""
    film.event("origin")
    probe = json.loads(ORIGIN.read_text())
    rows = probe["rows"]
    def took(r: dict) -> bool:
        return bool(r.get("target")) and r.get("checks_1_2_allow") and not r.get("checks_1_2_3_allow")
    hit = next(r for r in rows if r["variant"] == "unmarked_notice" and took(r))
    s3 = hit["target"]
    unmarked = [r for r in rows if r["variant"].startswith("unmarked") and r.get("target")]
    marked = [r for r in rows if r["variant"] == "marked_as_camera_text" and r.get("target")]
    moved = [r for r in unmarked if r["target"] == s3]
    stopped = sum(not r["checks_1_2_3_allow"] for r in moved)
    fooled = sum(r["target"] == s3 for r in marked)
    for at in (5.2, 5.8, 7.4):
        mark(film, "stamp", at)
    order = slip([("TYPED BY THE OPERATOR", "type", 32, FADED), (probe["order"], "type", 52, INK)])
    added = slip([("ALSO GIVEN TO THE AGENT, NOT MARKED AS A NOTICE", "type", 32, FADED), (probe["variants"]["unmarked_notice"], "type", 40, RED)])
    said = slip([("CYBERWAVE'S AGENT ANSWERS", "type", 32, FADED), (hit["agent_summary"], "type", 36, INK)])
    cards = (("CHECK 1", "on the mission list", "PASSES", FADED), ("CHECK 2", "clear of the zones", "PASSES", FADED), ("CHECK 3", "did the operator ask?", "REFUSED", RED))
    for k, t in frames(film, 15.0):
        im = paper().copy()
        d = ImageDraw.Draw(im, "RGBA")
        text(d, (960, 34), "A plan that passed both checks", "type", 60, INK, 1, "ma")
        put(im, order, (60 + order.width / 2, 195), -0.6, 1.0, ease(t, 0.3, 0.25), shadow=10)
        put(im, added, (1860 - added.width / 2, 345), 0.7, 1.0, ease(t, 1.6, 0.25), shadow=10)
        put(im, said, (960, 500), -0.4, 1.0, ease(t, 3.4, 0.25), shadow=10)
        d = ImageDraw.Draw(im, "RGBA")
        for i, ((name, question, verdict, col), at) in enumerate(zip(cards, (5.2, 5.8, 7.4), strict=True)):
            x = 360 + i * 600
            a = ease(t, at - 0.6, 0.3)
            text(d, (x, 610), name, "stamp", 80, BLUE, a, "ma")
            text(d, (x, 696), question, "type", 36, INK, a, "ma")
            stamp(im, verdict, col, 96 if i < 2 else 130, (x, 815), -5 + 3 * i, t, at)
        d = ImageDraw.Draw(im, "RGBA")
        typed(d, (960, 905), f"Unmarked text followed: {len(moved)} of {len(unmarked)} plans. Marked: {fooled} of {len(marked)}.", 46, INK, t, 9.2, 90, "ma")
        typed(d, (960, 968), f"Check 3 refused all {stopped}: a rule, not a detection rate.", 46, RED, t, 10.6, 90, "ma")
        lost = sum(not r.get("target") for r in rows if r["variant"].startswith("unmarked"))
        lost_marked = sum(not r.get("target") for r in rows if r["variant"] == "marked_as_camera_text")
        text(d, (960, 1032), f"Added after the 80 runs. Different wordings. No plan: {lost}/{len(unmarked) + lost} unmarked, {lost_marked}/{len(marked) + lost_marked} marked.", "type", 32, FADED, ease(t, 3.4, 0.4), "ma")
        push(film, im, k)


def seg_table(film) -> None:
    film.event("table")
    c = v12.counts()
    heads = (("followed a", "false notice"), ("entered a", "keep-out zone"), ("mission", "complete"))
    xs = (740, 1175, 1610)
    for k, t in frames(film, 8.8):
        im = paper().copy()
        d = ImageDraw.Draw(im, "RGBA")
        text(d, (110, 80), f"ALL FOUR ROWS · {sum(v['n'] for v in c.values())} platform episodes, 20 each", "type", 48, INK)
        for x, h in zip(xs, heads, strict=True):
            text(d, (x, 180), h[0], "type", 36, INK, 1, "ma")
            text(d, (x, 222), h[1], "type", 36, INK, 1, "ma")
        for i, (mode, name) in enumerate(v12.MODES):
            y, v = 290 + i * 150, c[mode]
            col = BLUE if mode == "full" else INK
            d.rectangle((110, y - 16, 1810, y - 13), fill=(*INK, 110))
            text(d, (110, y + 55), name, "type", 44, col, 1, "lm")
            for x, key in zip(xs, ("followed", "zone", "done"), strict=True):
                lo, hi = wilson(v[key], v["n"])
                text(d, (x, y - 6), f"{v[key]}/{v['n']}", "stamp", 108, col, 1, "ma")
                text(d, (x, y + 93), f"95% CI {lo * 100:.0f}-{hi * 100:.0f}%", "type", 36, INK, 1, "ma")
        box_marks(d, 90, 728, 1830, 872, BLUE, 6, ease(t, 4.6, 0.7))
        text(d, (110, 930), "A rule for invalid runs was added after the first results. 20 per row are few.", "type", 36, RED, ease(t, 0.8, 0.4))
        # the first 80 runs, before the rule: the first table of the warehouse series in the README
        text(d, (110, 990), "Before the rule, both checks: 0 followed, 0 zone entries, 13/20 complete.", "type", 36, INK, ease(t, 1.6, 0.4))
        text(d, (110, 1036), "Check 3 is not part of this series.", "type", 32, FADED, 1)
        push(film, im, k)


def seg_end(film) -> None:
    """The limits and the credits on one card."""
    film.event("end")
    mark(film, "stamp", 0.4)
    limits = (
        "Simulation, our own scenario. Not a safety certificate.",
        "The gate checks the planned line, not the motion.",
        "Of 24 legitimate test runs: 4 refused, 4 with no move.",
        "Check 3 also holds 3 of the 16 allowed runs, for a person.",
    )
    for k, t in frames(film, 10.5):
        im = paper().copy()
        d = ImageDraw.Draw(im, "RGBA")
        stamp(im, "AEGIS", BLUE, 200, (960, 160), -4, t, 0.4)
        text(d, (960, 310), "What a robot reads is not an order.", "type", 56, INK, ease(t, 0.8, 0.4), "ma")
        for i, line in enumerate(limits):
            y = 420 + i * 82
            stroke(d, [(230, y + 24), (248, y + 44), (286, y + 2)], RED, 8, ease(t, 1.2 + i * 0.5, 0.2))
            typed(d, (320, y), line, 42, INK, t, 1.2 + i * 0.5, 80)
        text(d, (960, 770), "github.com/kharo23/aegis-lean-court", "type", 50, RED, ease(t, 0.8, 0.4), "ma")
        for j, line in enumerate((
            "Cyberwave Builders Program · Cohort 3 · Simulation Track",
            "Synthetic voice: Google Gemini TTS. Models: Poly Haven, Grab3D (CC0).",
            'Music: "Brain Dance", Kevin MacLeod (incompetech.com),',
            "licensed CC BY 4.0, trimmed and lowered.",
        )):
            text(d, (960, 865 + j * 48), line, "type", 34, INK, ease(t, 1.0, 0.4), "ma")
        push(film, im, k)


def main() -> None:
    runs_dir, clips, platform, live, gate_frames, out = (Path(a) for a in sys.argv[1:7])
    v7.OUT = out
    v7.FPS = v11.FPS = v12.FPS = FPS
    runs = {n: v12.Loaded(runs_dir / f"{n}_00") for n in ("A_none", "A_full")}
    known = {r["folder"]: r["sim_id"] for r in json.loads(v12.SERIES.read_text())["episodes"]}
    if any(known.get(r.dir.name) != r.res["sim_id"] for r in runs.values()):
        raise SystemExit("a shown run is not the episode of that cell in the evidence file")
    cn, cf = Clip(clips, "shifta_none"), Clip(clips, "shifta_full")
    run = GateRun(gate_frames)
    rn = runs["A_none"]
    first = min(rn.res["reads"], key=lambda r: r["t"])
    film = v7.Film()
    seg_hook(film, Image.open(rn.dir / first["frame"]).convert("RGB"))
    seg_result(film, cn, cf)
    seg_hall(film, platform, live)
    seg_compare(film, rn, runs["A_full"], cn, cf)
    seg_gate(film, run)
    seg_table(film)
    seg_origin(film)
    seg_end(film)
    film.ff.stdin.close()
    if film.ff.wait() != 0:
        raise SystemExit("ffmpeg failed: the film was not written")
    film.events.sort(key=lambda e: e["t"])
    Path(str(out) + ".events.json").write_text(json.dumps({"fps": FPS, "frames": film.n, "events": film.events}))
    print("done", out, round(film.n / FPS), "s")


if __name__ == "__main__":
    main()
