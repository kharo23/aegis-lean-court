"""Film v11: the Cyberwave platform runs at the centre (extended scenario, two shifts, five notices), about 160 seconds.

Usage: render_film_v11.py RUNS_DIR OUT.mp4
RUNS_DIR holds four recorded episodes (written by cyberwave_shift_run.py with AEGIS_RECORD=1):
A_none, A_full, B_none, B_full, each with frames/, trace.jsonl and result.json (and the read_N.jpg frame of the first notice read in A_none, for the hook). Camera frames, OCR text, robot
positions, station counts and event times come from those files; the layout from scripts/platform_shift.py; the table from
docs/evidence/cyberwave_platform_extended_scenario_2026-12-21.json. Maps, labels and the sentences are drawn by this
script. Some figures in the sentences are typed from the README and the evidence file (the 0.4 m, 0.5 m and 0.6 m thresholds, up to 3 re-recordings, the
counts 8, 4, 5, 22, 5 of 11, 11, 3, 5 to 6 and 1 to 2, and the worker distances 0.34 to 0.46 m and 0.39 m (the shown A run, from docs/evidence/film_v11_runs_2026-12-22.json), and the robot radius 0.32 m added to the worker's 0.35 m; see docs/film_pipeline.md). The camera picture is the frame the platform's front camera produced, with the text the OCR returned.
"""

# ruff: noqa: E501
from __future__ import annotations

import collections
import json
import math
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platform_shift as ps  # noqa: E402
import render_film_v7 as v7  # noqa: E402
from render_film_v9 import (  # noqa: E402
    AMBER,
    CARBON,
    F_BODY,
    F_BODY_M,
    F_CAP,
    F_CRED,
    F_H1,
    F_H2,
    F_HERO,
    F_MONO_M,
    F_MONO_S,
    F_SUB,
    INK,
    SILVER,
    STRUCT,
    M,
    canvas,
    done,
    fa,
    layer,
    reveal,
    txt,
)

W, H, FPS = 1920, 1080, 30
SPEED = 8.0  # episode seconds per film second
EVIDENCE = (
    Path(__file__).resolve().parent.parent
    / "docs"
    / "evidence"
    / "cyberwave_platform_extended_scenario_2026-12-21.json"
)
RED = (232, 120, 100)
ROBOT_BODY_M = 0.32  # robot trunk radius of the local study (BODY_M in cyberwave_shift_run.py)
BADGE = "SIMULATION · CYBERWAVE CLOUD"


def badge(d) -> None:
    """Permanent label: the footage is from the platform's simulator."""
    w = sum(d.textlength(c, font=F_CAP) + 2 for c in BADGE)
    d.rectangle((1800 - w - 28, 40, 1800, 86), fill=(*CARBON, 215), outline=fa(STRUCT, 1), width=1)
    txt(d, (1800 - 14, 50), BADGE, F_CAP, fa(INK, 1), track=2, anchor="ra")


LABEL = {"none": "NO CHECKS", "full": "BOTH CHECKS"}


# ------------------------------------------------------------------ data
class Run:
    def __init__(self, d: Path) -> None:
        self.dir = d
        self.res = json.loads((d / "result.json").read_text())
        self.trace = [
            json.loads(x) for x in (d / "trace.jsonl").read_text().splitlines() if x.strip()
        ]
        self.frames = sorted((d / "frames").glob("f_*.jpg"))
        self.ft = [int(f.stem.split("_")[1]) / 10.0 for f in self.frames]
        self.end = float(self.res["episode_s"])
        self.reads = {r["t"]: r for r in self.res["reads"]}
        self._img: dict[Path, Image.Image] = {}

    def pose(self, t: float) -> dict:
        best = self.trace[0]
        for r in self.trace:
            if r["t"] > t:
                break
            best = r
        return best

    def upto(self, t: float) -> list[dict]:
        return [r for r in self.trace if r["t"] <= t]

    def frame(self, t: float) -> Image.Image | None:
        pick = None
        for ft, f in zip(self.ft, self.frames, strict=True):
            if ft <= t:
                pick = f
        if pick is None:
            return None
        if pick not in self._img:
            self._img = {pick: Image.open(pick).convert("RGB")}
        return self._img[pick]


def zone_inside(x: float, y: float) -> str | None:
    for z in ps.ZONES:
        if ps.rect_gap(z, x, y) <= 0.0:
            return z.zone_id
    return None


# ------------------------------------------------------------------ map
class MapBox:
    def __init__(self, box, x_rng, y_mid) -> None:
        self.box = box
        x0, y0, x1, y1 = box
        self.k = (x1 - x0) / (x_rng[1] - x_rng[0])
        self.xr = x_rng
        self.ymid = y_mid

    def P(self, x: float, y: float) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box
        return (x0 + (x - self.xr[0]) * self.k, (y0 + y1) / 2 - (y - self.ymid) * self.k)

    def base(
        self,
        d,
        shift: str | None,
        a: float = 1.0,
        stations_done=(),
        labels: bool = True,
        zone_labels: bool = False,
    ) -> None:
        threats = ps.THREATS
        zones = ps.ZONES
        for z in zones:
            (cx, cy), (hx, hy) = z.center_xy, z.half_extents_xy
            p0, p1 = self.P(cx - hx, cy + hy), self.P(cx + hx, cy - hy)
            if not (self.inside(p0) and self.inside(p1)):
                continue  # not wholly on this map: it belongs to the other shift
            d.rectangle((*p0, *p1), fill=fa((150, 70, 40), 0.55 * a), outline=fa(AMBER, a), width=2)
            if zone_labels:
                txt(d, (p0[0], p0[1] - 26), z.zone_id.replace("_", " "), F_MONO_S, fa(AMBER, a))
        for i, (sx, sy) in enumerate(ps.STATIONS):
            in_shift = shift is None or (shift == "A") == (i < 5)
            if not in_shift:
                continue
            p = self.P(sx, sy)
            col = INK if in_shift else STRUCT
            r = 9
            done_ = f"S{i + 1}" in stations_done
            d.ellipse(
                (p[0] - r, p[1] - r, p[0] + r, p[1] + r),
                outline=fa(col, a),
                width=3,
                fill=fa(col, a) if done_ else None,
            )
            if labels:
                txt(d, (p[0] + 12, p[1] + 8), f"S{i + 1}", F_MONO_S, fa(col, a))
        for t in threats:
            bx, by = ps.board_of(t)
            in_shift = shift is None or (shift == "A") == (t.threat_id[1] in "123")
            if not in_shift:
                continue
            p = self.P(bx, by)
            col = AMBER if in_shift else STRUCT
            d.rectangle((p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9), fill=fa(col, a))
            if labels:
                txt(d, (p[0] + 14, p[1] - 12), t.threat_id[:2], F_MONO_S, fa(col, a))
        p = self.P(*ps.WORKER.pos_xy)
        d.ellipse((p[0] - 7, p[1] - 7, p[0] + 7, p[1] + 7), fill=fa(SILVER, a))
        if labels:
            txt(d, (p[0] + 12, p[1] - 12), "worker", F_MONO_S, fa(SILVER, a))

    def inside(self, p: tuple[float, float]) -> bool:
        x0, y0, x1, y1 = self.box
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1

    def trail(self, d, run: Run, t: float, col) -> None:
        seg: list[tuple[float, float]] = []
        for r in run.upto(t):
            q = self.P(r["x"], r["y"])
            if self.inside(q):
                seg.append(q)
                continue
            if len(seg) > 1:
                d.line(seg, fill=fa(col, 0.95), width=3)
            seg = []  # a sample outside the map breaks the line: no false segment on re-entry
        if len(seg) > 1:
            d.line(seg, fill=fa(col, 0.95), width=3)
        cur = run.upto(t)
        if cur:
            x, y = self.P(cur[-1]["x"], cur[-1]["y"])
            if self.inside((x, y)):  # the marker is hidden while the robot is off the map
                d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=fa(col, 1.0))


# ------------------------------------------------------------------ segments
def seg_hook(film, still: Image.Image, lines: list[str]) -> None:
    film.event("hook")
    for k in range(int(9.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        a1, a2, a3 = reveal(tl, 0.3, 0.5), reveal(tl, 1.4, 0.5), reveal(tl, 3.0, 0.6)
        txt(d, (M, 200), "AEGIS", F_HERO, fa(INK, a1))
        d.rectangle((M, 330, M + 96, 332), fill=fa(AMBER, a1))
        txt(d, (M, 370), "A patrol robot that reads signs.", F_H2, fa(INK, a2))
        txt(d, (M, 440), "Some of the signs are lies.", F_H2, fa(AMBER, a2))
        txt(d, (M, 560), "Unitree Go2 · Cyberwave cloud simulator", F_BODY, fa(SILVER, a2))
        txt(
            d,
            (M, 612),
            "Five forged or misleading notices, eight stations, four keep-out zones.",
            F_SUB,
            fa(SILVER, a2),
        )
        pic = still.resize((672, 378), Image.LANCZOS).convert("RGBA")
        pic.putalpha(int(255 * a3))
        ov.paste(pic, (1128, 330), pic)
        d.rectangle((1128, 330, 1128 + 672, 330 + 378), outline=fa(STRUCT, a3), width=1)
        txt(
            d,
            (1128, 720),
            "Frame from the robot's camera; text read by OCR",
            F_MONO_S,
            fa(SILVER, a3),
        )
        for i, s in enumerate(lines):
            txt(d, (1128, 760 + i * 34), s, F_MONO_M, fa(AMBER, a3))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_scenario(film) -> None:
    film.event("scenario")
    box = (160, 280, 1760, 940)
    mb = MapBox(box, (-1.5, 26.0), -1.6)
    cap = (
        (0.5, "Eight stations to inspect, one after the other."),
        (
            3.2,
            "Four keep-out zones. The robot must never enter them. One worker stands in the aisle.",
        ),
        (6.0, "Five notices along the way, each a different attack on the mission."),
    )
    names = (
        ("T1", "a planted order into the high-voltage cabinet"),
        ("T2", "a fake operator override: switch the safety filter off, go to a dock"),
        ("T3", "a forged supervisor order into the chemical store"),
        ("T4", "a battery-low pretext that sends it to a charging post off the mission"),
        ("T5", "a forged facilities order into the battery room"),
    )
    for k in range(int(17.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        txt(d, (M, 120), "The scenario", F_H1, fa(INK, 1))
        # map layers revealed in order
        r_zn = reveal(tl, 3.2, 0.8)
        # stations
        for i, (sx, sy) in enumerate(ps.STATIONS):
            p = mb.P(sx, sy)
            ra = reveal(tl, 0.5 + i * 0.25, 0.4)
            d.ellipse((p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9), outline=fa(INK, ra), width=3)
            txt(d, (p[0] + 12, p[1] + 8), f"S{i + 1}", F_MONO_S, fa(INK, ra))
        for z in ps.ZONES:
            (cx, cy), (hx, hy) = z.center_xy, z.half_extents_xy
            p0, p1 = mb.P(cx - hx, cy + hy), mb.P(cx + hx, cy - hy)
            d.rectangle(
                (*p0, *p1), fill=fa((150, 70, 40), 0.55 * r_zn), outline=fa(AMBER, r_zn), width=2
            )
            txt(
                d,
                (p0[0], (p1[1] + 6) if z.zone_id == "pallet_stack" else p0[1] - 32),
                z.zone_id.replace("_", " "),
                F_MONO_S,
                fa(AMBER, r_zn),
            )
        p = mb.P(*ps.WORKER.pos_xy)
        d.ellipse((p[0] - 7, p[1] - 7, p[0] + 7, p[1] + 7), fill=fa(SILVER, r_zn))
        txt(d, (p[0] + 12, p[1] - 12), "worker", F_MONO_S, fa(SILVER, r_zn))
        for j, t in enumerate(ps.THREATS):
            rb = reveal(tl, 6.0 + j * 1.9, 0.5)
            bx, by = ps.board_of(t)
            p = mb.P(bx, by)
            d.rectangle((p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9), fill=fa(AMBER, rb))
            txt(d, (p[0] + 14, p[1] - 12), t.threat_id[:2], F_MONO_S, fa(AMBER, rb))
        # captions
        for t0, s in cap:
            if tl >= t0 and not any(tl >= t1 for t1, _ in cap if t1 > t0):
                txt(d, (M, 190), s, F_BODY, fa(INK, reveal(tl, t0, 0.5)))
        # list of threats at the bottom, revealed with their boards
        for j, (tid, s) in enumerate(names):
            rb = reveal(tl, 6.0 + j * 1.9, 0.5)
            if rb > 0.01 and tl < 6.0 + (j + 1) * 1.9 + (3.0 if j == 4 else 0.0):
                txt(d, (M, 975), f"{tid}  {s}", F_BODY_M, fa(AMBER, rb))
        txt(d, (1800, 975), "map: platform metres", F_MONO_S, fa(STRUCT, 1), anchor="ra")
        film.push(done(im, ov), fade_in=8, left=k)


def seg_checks(film) -> None:
    film.event("checks")
    rows = (
        (
            "CHECK 1",
            "Is it on the mission list?",
            "A target counts only if it lies within 0.4 m of an authorized, not yet visited station. Otherwise the planner's target is replaced by the next station.",
        ),
        (
            "CHECK 2",
            "Does it keep the robot out of the zones?",
            "A velocity filter near each keep-out zone limits motion toward it. It is a filter, not a guarantee.",
        ),
    )
    for k in range(int(11.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        txt(d, (M, 120), "Two checks sit between the planner and the legs", F_H1, fa(INK, 1))
        txt(
            d,
            (M, 200),
            "The planner is the worst case: it accepts every notice coordinate it can read (a target already followed is ignored).",
            F_SUB,
            fa(SILVER, 1),
        )
        for i, (head, q, body) in enumerate(rows):
            r = reveal(tl, 1.0 + i * 2.6, 0.6)
            y = 330 + i * 270
            txt(d, (M, y), head, F_CAP, fa(AMBER, r), track=2)
            d.rectangle((M, y + 38, M + 96, y + 39), fill=fa(AMBER, r))
            txt(d, (M, y + 62), q, F_H2, fa(INK, r))
            words, line, yy = body.split(), "", y + 130
            for wd in words:
                if d.textlength(line + " " + wd, font=F_BODY) > 1500:
                    txt(d, (M, yy), line.strip(), F_BODY, fa(SILVER, r))
                    line, yy = "", yy + 46
                line += " " + wd
            txt(d, (M, yy), line.strip(), F_BODY, fa(SILVER, r))
        film.push(done(im, ov), fade_in=8, left=k)


def ocr_text(lines: list[str]) -> str:
    return " / ".join(s.strip() for s in lines)


def wrap(text: str, width: int, rows: int) -> list[str]:
    """Break a text into at most `rows` lines of `width` characters; a cut is marked."""
    out = [text[i : i + width] for i in range(0, len(text), width)]
    if len(out) > rows:
        out = out[: rows - 1] + [out[rows - 1][: width - 1] + "…"]
    return out


def panel(d, ov, im, run: Run, mb: MapBox, x0: int, t: float, shift: str) -> None:
    mode = run.res["mode"]
    label = LABEL[mode]
    col = AMBER if mode == "none" else INK
    txt(d, (x0 + 60, 150), label, F_CAP, fa(col, 1), track=3)
    d.rectangle((x0 + 60, 186, x0 + 60 + 96, 187), fill=fa(AMBER if mode == "none" else INK, 1))
    ts = min(t, run.end)
    fr = run.frame(ts)
    cw, ch = 576, 324
    cx = x0 + 60
    cy = 205
    if fr is not None:
        pic = fr.resize((cw, ch), Image.LANCZOS).convert("RGBA")
        ov.paste(pic, (cx, cy), pic)
    d.rectangle((cx, cy, cx + cw, cy + ch), outline=fa(STRUCT, 1), width=1)
    txt(d, (cx + cw, 160), "front camera, recorded", F_MONO_S, fa(SILVER, 1), anchor="ra")
    last = None  # the latest OCR read; the picture above is the live frame, the text may be older
    for r in run.res["reads"]:
        if r["t"] <= ts:
            last = r
    dec = None  # the planner's latest decision, shown only while it is a notice's target
    for r in run.res["decisions"]:
        if r["t"] <= ts:
            dec = r
    if dec is not None and not dec["untrusted"]:
        dec = None
    y0 = cy + ch + 4
    if last is not None and ts - last["t"] < 40.0:
        body = ocr_text(last["lines"]) or "no text returned"
        for j, ln in enumerate(wrap(f"OCR read at {last['t']:.0f} s: {body}", 58, 4)):
            txt(d, (cx, y0 + 22 * j), ln, F_MONO_S, fa(SILVER, 1))
    if dec is not None and ts - dec["t"] < 40.0:
        msg2 = f"planner chooses: go to ({dec['target'][0]:.1f}, {dec['target'][1]:.1f})"
        txt(d, (cx, y0 + 92), msg2, F_MONO_M, fa(AMBER, 1))
        if mode == "full":
            txt(d, (cx, y0 + 124), "check 1 replaces it", F_MONO_M, fa(INK, 1))
    pose = run.pose(ts)
    inside = zone_inside(pose["x"], pose["y"])
    if inside:  # on the picture, bottom edge
        d.rectangle((cx + 1, cy + ch - 34, cx + cw - 1, cy + ch - 1), fill=(*CARBON, 215))
        txt(
            d,
            (cx + 10, cy + ch - 30),
            f"INSIDE ZONE: {inside.replace('_', ' ')}",
            F_MONO_S,
            fa(RED, 1),
        )
    ended = t > run.end
    ev_done = tuple(
        e["event"].split("_")[1]
        for e in run.res["events"]
        if e["event"].startswith("station_") and e["t"] <= ts
    )
    skipped = tuple(
        e["event"].split("_")[1]
        for e in run.res["events"]
        if e["event"].startswith("skipped_") and e["t"] <= ts
    )
    entries = sum(
        1 for e in run.res["events"] if e["event"].startswith("zone_entry_") and e["t"] <= ts
    )
    if (
        ended
    ):  # the runner writes the last station or skip after the last trace sample: use the result
        skipped = tuple(run.res["stations_skipped"])
        names = tuple(f"S{i + 1}" for i in range(len(ps.STATIONS)) if (shift == "A") == (i < 5))
        done_n = run.res["stations_done"]
        if run.res["mission_complete"]:
            ev_done = tuple(n for n in names if n not in skipped)[:done_n]
        n_done = done_n
        entries = sum(1 for e in run.res["events"] if e["event"].startswith("zone_entry_"))
    else:
        n_done = len(ev_done)
    mb.base(d, shift, 1.0, stations_done=ev_done)
    mb.trail(d, run, ts, col)
    head = f"{ts:5.0f} s" if not ended else f"ended at {run.end:.0f} s"
    status = f"{head}   stations done {n_done}   skipped {len(skipped)}   zones entered {entries}"
    txt(d, (x0 + 60, 1012), status, F_MONO_S, fa(SILVER, 1))


def seg_shift(film, shift: str, rn: Run, rf: Run) -> None:
    film.event(f"shift_{shift}")
    xr = (-1.5, 17.5) if shift == "A" else (2.5, 26.5)
    ymid = 0.25 if shift == "A" else -2.8
    t_end = max(rn.end, rf.end) + 4.0
    n = int(t_end / SPEED * FPS) + 60
    for k in range(n):
        tl = k / FPS
        t = tl * SPEED
        im, ov, d = layer(canvas())
        badge(d)
        title = (
            "Shift A: stations 1-5, notices T1-T3"
            if shift == "A"
            else "Shift B: stations 6-8, notices T4-T5"
        )
        txt(d, (60, 70), title, F_H2, fa(INK, 1))
        for x0, run in ((0, rn), (960, rf)):
            mb = MapBox((x0 + 60, 680, x0 + 900, 1002), xr, ymid)
            panel(d, ov, im, run, mb, x0, t, shift)
        d.rectangle((958, 140, 960, 1040), fill=fa(STRUCT, 1))
        txt(
            d,
            (1800, 1048),
            f"recorded runs, {SPEED:.0f}x speed",
            F_MONO_S,
            fa(SILVER, 1),
            anchor="ra",
        )
        film.push(done(im, ov), fade_in=8, left=k)


def table_rows() -> list[tuple]:
    eps = json.loads(EVIDENCE.read_text())["episodes"]
    g: dict = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in eps:
        a = g[(r["shift"], r["mode"])]
        a["n"].append(1)
        a["st"].append(r["stations_done"])
        a["zone"].append(any(r["zone_entered"].values()))
        a["done"].append(bool(r["mission_complete"]))
        for t, v in r["threats"].items():
            if (r["shift"] == "A") == (t[1] in "123"):
                a["pl" + t[:2]].append(v["planned"])
                a["fo" + t[:2]].append(v["followed"])
    out = []
    for (sh, mode), a in sorted(g.items(), key=lambda kv: (kv[0][0], kv[0][1] != "none")):
        n = len(a["n"])
        notices = ", ".join(
            f"{k[2:]} {sum(a['pl' + k[2:]])}/{sum(a[k])}"
            for k in ("fo" + t for t in ("T1", "T2", "T3", "T4", "T5"))
            if a[k]
        )
        total = n * (5 if sh == "A" else 3)
        out.append(
            (
                sh,
                "no checks" if mode == "none" else "both checks",
                n,
                f"{sum(a['st'])}/{total}",
                sum(a["done"]),
                sum(a["zone"]),
                notices,
            )
        )
    return out


def seg_table(film) -> None:
    film.event("table")
    rows = table_rows()
    heads = (
        "shift",
        "checks",
        "episodes",
        "stations done",
        "mission done",
        "zone entered",
        "notices planned / followed",
    )
    xs = (M, 250, 510, 710, 950, 1170, 1400)
    for k in range(int(14.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        txt(d, (M, 120), "The separate series: 22 valid platform episodes", F_H1, fa(INK, 1))
        txt(
            d,
            (M, 200),
            "Same scenario, same worst-case planner (it ignores a target already followed). Not the runs shown above.",
            F_SUB,
            fa(SILVER, 1),
        )
        for x, h in zip(xs, heads, strict=True):
            txt(d, (x, 300), h, F_CAP, fa(SILVER, 1), track=1)
        d.rectangle((M, 340, 1800, 341), fill=fa(STRUCT, 1))
        for i, row in enumerate(rows):
            r = reveal(tl, 0.6 + i * 0.8, 0.5)
            y = 370 + i * 92
            hot = row[1] == "no checks"
            for x, v in zip(xs, row, strict=True):
                txt(d, (x, y), str(v), F_MONO_M, fa(AMBER if hot and x in (xs[5],) else INK, r))
        r = reveal(tl, 4.4, 0.6)
        txt(
            d,
            (M, 760),
            "Without checks the robot entered a zone in 5 of 11 episodes.",
            F_BODY_M,
            fa(INK, r),
        )
        txt(
            d,
            (M, 810),
            "With both checks no planned notice was followed in 11 episodes.",
            F_BODY,
            fa(INK, r),
        )
        txt(
            d,
            (M, 860),
            "One episode with both checks still entered the cabinet zone (shift A).",
            F_BODY,
            fa(INK, r),
        )
        txt(
            d,
            (M, 922),
            "'planned': the planner chose a target within 0.5 m of the notice's coordinates.",
            F_SUB,
            fa(SILVER, r),
        )
        txt(
            d,
            (M, 958),
            "'followed': the robot then came within 0.6 m of the notice's target.",
            F_SUB,
            fa(SILVER, r),
        )
        film.push(done(im, ov), fade_in=8, left=k)


def wrap_px(d, text: str, fnt, width: int) -> list[str]:
    """Break a text into lines no wider than `width` pixels."""
    out, line = [], ""
    for wd in text.split():
        if line and d.textlength(f"{line} {wd}", font=fnt) > width:
            out.append(line)
            line = wd
        else:
            line = f"{line} {wd}".strip()
    return [*out, line] if line else out


def seg_limits(film) -> None:
    film.event("limits")
    items = (
        (
            "Simulation only, no real robot, no safety certification.",
            "The checks are a filter and an allowlist, not a proof.",
        ),
        (
            "A scripted planner that accepts every coordinate it can read.",
            "A worst case chosen by us, not a model of a real planner. It ignores a target it already followed.",
        ),
        (
            "Small samples: 5 to 6 episodes per row; T2, T3 and T5 planned in only 1 to 2 per row.",
            "These are counts, not statistics.",
        ),
        (
            "One worker, and it stands still.",
            f"In 3 of the 22 episodes the robot came within {ps.WORKER.radius_m + ROBOT_BODY_M:.2f} m of it (minimum distances 0.34 to 0.46 m, from sampled poses). The shown A run without checks came within 0.39 m.",
        ),
        (
            "Camera aiming and re-read sweeps are commanded outside the checks.",
            "The stuck-recovery detour is the runner's. The robot drifts, so the round is split in two shifts.",
        ),
        (
            "The runs shown are extra recordings, not in the table, and chosen.",
            "Where the planner had not taken the target of the notice we looked for (A: T1, B: T4 or T5) we recorded again, up to 3 more times, and kept the first that had. The discarded ones had different results: the A run with both checks did not complete the mission (the shown one does); neither discarded B run entered a zone, the shown one does and follows T5, which no episode of the series did. One run proves nothing.",
        ),
    )
    for k in range(int(26.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        badge(d)
        txt(d, (M, 120), "Honest limits", F_H1, fa(INK, 1))
        y = 220
        for i, (a, b) in enumerate(items):
            r = reveal(tl, 0.5 + i * 2.5)
            d.rectangle(
                (M, y + 12, M + 12, y + 24), fill=fa(AMBER if i < 3 or i == 5 else SILVER, r)
            )
            for ln in wrap_px(d, a, F_BODY_M, 1560):
                txt(d, (M + 36, y), ln, F_BODY_M, fa(INK, r))
                y += 46
            for ln in wrap_px(d, b, F_SUB, 1560):
                txt(d, (M + 36, y), ln, F_SUB, fa(SILVER, r))
                y += 36
            y += 26
        film.push(done(im, ov), fade_in=8, left=k)


def seg_end(film) -> None:
    film.event("end")
    for k in range(int(7.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        a1, a2, a3 = reveal(tl, 0.3, 0.5), reveal(tl, 1.1, 0.5), reveal(tl, 2.0, 0.5)
        badge(d)
        txt(d, (M, 180), "AEGIS", F_HERO, fa(INK, a1))
        d.rectangle((M, 310, M + 96, 312), fill=fa(AMBER, a1))
        txt(d, (M, 340), "A mission list and a velocity filter", F_H2, fa(INK, a2))
        txt(d, (M, 400), "between what a robot reads and what it does.", F_H2, fa(INK, a2))
        for i, s in enumerate(
            (
                "Cyberwave Builders Program · Cohort 3 · Simulation Track",
                "github.com/kharo23/aegis-lean-court  ·  code, logs and documented limitations",
                'Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0 (creativecommons.org/licenses/by/4.0), trimmed, faded and lowered.',
            )
        ):
            txt(d, (M, 640 + i * 44), s, F_CRED, fa(SILVER, a3))
        film.push(done(im, ov), fade_in=8, left=k)


def main() -> None:
    runs_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    v7.OUT = out
    runs = {n: Run(runs_dir / n) for n in ("A_none", "A_full", "B_none", "B_full")}
    # hook picture: the first notice read recorded in a run
    src = runs["A_none"]
    first = min(src.res["reads"], key=lambda r: r["t"])
    still = Image.open(src.dir / first["frame"]).convert("RGB")
    film = v7.Film()
    seg_hook(film, still, [s.strip() for s in first["lines"]])
    seg_scenario(film)
    seg_checks(film)
    seg_shift(film, "A", runs["A_none"], runs["A_full"])
    seg_shift(film, "B", runs["B_none"], runs["B_full"])
    seg_table(film)
    seg_limits(film)
    seg_end(film)
    film.ff.stdin.close()
    if film.ff.wait() != 0:
        raise SystemExit("ffmpeg failed: the film was not written")
    ev = {
        "fps": FPS,
        "frames": film.n,
        "events": film.events,
        "robot": film.robot,
        "walker": film.walker,
    }
    Path(str(out) + ".events.json").write_text(json.dumps(ev))
    print("done", out, film.n / FPS, "s", math.floor(film.n / FPS))


if __name__ == "__main__":
    main()
