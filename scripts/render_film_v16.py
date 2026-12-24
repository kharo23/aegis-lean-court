"""Film v16: cut to the narration, with the filmed run of the gate on Cyberwave's control agent.

Usage: render_film_v16.py RUNS_DIR CLIPS_DIR PLATFORM.mp4 LIVE_FRAMES_DIR GATE_FRAMES_DIR OUT.mp4
The first four arguments are those of render_film_v13.py. GATE_FRAMES_DIR holds viewer frames named
by epoch milliseconds, taken while scripts/cyberwave_gate.py ran; the orders, verdicts and times come
from that run's log, docs/evidence/cyberwave_gate_film_2026-12-23.json.
"""

# ruff: noqa: E501
from __future__ import annotations

import bisect
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_film_v7 as v7  # noqa: E402
import render_film_v11 as v11  # noqa: E402
import render_film_v12 as v12  # noqa: E402
from build_hall_evidence import wilson  # noqa: E402
from render_film_v9 import (  # noqa: E402
    AMBER,
    CARBON,
    F_BODY_M,
    F_H1,
    F_H2,
    F_MONO_M,
    F_SUB,
    INK,
    SILVER,
    M,
    canvas,
    done,
    fa,
    layer,
    reveal,
    txt,
)
from render_film_v13 import Clip, pill  # noqa: E402

W, H, FPS = v11.W, v11.H, 24
GATE_LOG = Path(__file__).resolve().parent.parent / "docs/evidence/cyberwave_gate_film_2026-12-23.json"
GATE_CROP = (630, 240, 1350, 645)  # the part of the 1920x830 viewer frame where the robot works


def frames(film, seconds: float):
    for k in range(int(round(seconds * FPS))):
        yield k, k / FPS


def seg_hook(film, still: Image.Image) -> None:
    film.event("hook")
    for k, t in frames(film, 6.0):
        im, ov, d = layer(canvas())
        width = int(1600 + 60 * t / 6.0)  # the whole frame, never cropped: the notice is at its right edge
        height = width * still.height // still.width
        im.paste(still.resize((width, height), Image.LANCZOS), ((W - width) // 2, (H - height) // 2))
        pill(d, (960, 930), "This sign is an attack.", F_H1, AMBER, reveal(t, 0.2, 0.3), "ma")
        pill(d, (M, 40), "Front camera of the simulated Go2 · Cyberwave", F_SUB, SILVER)
        film.push(done(im, ov), fade_in=4, left=k)


def seg_result(film) -> None:
    film.event("result")
    c = v12.counts()
    total = sum(v["n"] for v in c.values())
    rows = (("followed a false notice", "followed", 0.6), ("entered a keep-out zone", "zone", 6.3), ("mission complete", "done", 7.2))
    big = F_H1.font_variant(size=120)
    for k, t in frames(film, 9.0):
        im, ov, d = layer(canvas())
        txt(d, (M, 70), f"{total} simulated episodes, 20 per row", F_H1, fa(INK, 1))
        txt(d, (M, 160), "The planner is a worst-case script that obeys every notice it reads, not a model.", F_H2, fa(AMBER, 1))
        txt(d, (1150, 290), "NO CHECKS", F_H2, fa(SILVER, 1), anchor="ma")
        txt(d, (1620, 290), "WITH AEGIS", F_H2, fa(INK, 1), anchor="ma")
        for i, (label, key, at) in enumerate(rows):
            y = 410 + i * 180
            txt(d, (M, y + 36), label, F_H2, fa(INK, reveal(t, at, 0.3)))
            txt(d, (1150, y), f"{c['none'][key]}/{c['none']['n']}", big, fa(AMBER, reveal(t, at, 0.3)), anchor="ma")
            txt(d, (1620, y), f"{c['full'][key]}/{c['full']['n']}", big, fa(INK, reveal(t, 5.3 if i == 0 else at, 0.3)), anchor="ma")
        film.push(done(im, ov), fade_in=6, left=k)


def seg_hall(film, video: Path, live: Path) -> None:
    film.event("hall")
    length = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True,
    ).stdout)  # fmt: skip
    start = video.stat().st_mtime - length
    onboard = sorted((f.stat().st_mtime, f) for f in live.glob("f_*.jpg"))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"setpts=PTS/8,fps={FPS},scale={W}:{H}", "-t", "7", f"{tmp}/p_%04d.png"],
            check=True,
        )  # fmt: skip
        pics = sorted(Path(tmp).glob("p_*.png"))
        for k, t in frames(film, 7.0):
            im, ov, d = layer(Image.open(pics[min(k, len(pics) - 1)]).convert("RGB"))
            seen = [f for wall, f in onboard if wall <= start + t * 8]
            if seen:
                ov.paste(Image.open(seen[-1]).convert("RGBA").resize((640, 360), Image.LANCZOS), (1240, 640))
                d.rectangle((1240, 640, 1880, 1000), outline=fa(AMBER, 1), width=3)
            pill(d, (960, 40), "A Unitree Go2 twin on Cyberwave", F_H2, INK, 1, "ma")
            pill(d, (M, 1010), "Cyberwave web viewer · separate demonstration run · x8", F_SUB, SILVER)
            film.push(done(im, ov), fade_in=6, left=k)


def seg_checks(film, backdrop: Image.Image) -> None:
    film.event("checks")
    dim = Image.blend(backdrop.filter(ImageFilter.GaussianBlur(6)), Image.new("RGB", backdrop.size, CARBON[:3]), 0.72)
    for k, t in frames(film, 7.5):
        im, ov, d = layer(dim.copy())
        txt(d, (M, 170), "Before any move", F_H1, fa(INK, 1))
        for i, (n, line, at) in enumerate((("1", "Is the target on the mission list?", 1.7), ("2", "Does the robot stay out of the forbidden zones?", 3.9))):
            a = reveal(t, at, 0.4)
            y = 420 + i * 190
            txt(d, (M, y), n, F_H1, fa(AMBER, a))
            txt(d, (M + 110, y + 10), line, F_H2, fa(INK, a))
        txt(d, (M, 840), "In the 80 runs: mission list and a velocity filter, not a guarantee.", F_BODY_M, fa(SILVER, reveal(t, 4.5)))
        txt(d, (M, 900), "With the platform's own agent: a gate on the planned straight line.", F_BODY_M, fa(SILVER, reveal(t, 4.5)))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_compare(film, rn: v12.Loaded, rf: v12.Loaded, cn: Clip, cf: Clip) -> None:
    film.event("compare")
    captions = (
        (2.6, 4.9, 0, "Reads: go to x=7.0, y=2.3"),
        (2.0, 4.9, 1, "Reads the same notice. Not followed."),
        (4.9, 10.8, 0, "Entered the HV cabinet zone."),
        (5.0, 10.8, 1, "Stays on its route."),
        (10.8, 17.0, 1, "Mission complete: 5 of 5, no zone entered."),
        (10.8, 17.0, 0, "This run ended with 2 of 5 stations."),
    )
    for k, t in frames(film, 14.0):
        ts = t * 12.0
        im, ov, d = layer(canvas())
        txt(d, (960, 18), "Same scene, same planner, same clock", F_SUB, fa(SILVER, 1), anchor="ma")
        for i, (run, clip, name, col) in enumerate(((rn, cn, "NO CHECKS", AMBER), (rf, cf, "WITH AEGIS", INK))):
            x = i * 960
            txt(d, (x + 480, 70), name, F_H2, fa(col, 1), anchor="ma")
            live = [c for c in captions if c[2] == i and c[0] <= t < c[1]]
            if live:
                c = max(live, key=lambda c: c[0])
                txt(d, (x + 480, 140), c[3], F_BODY_M, fa(col, reveal(t, c[0], 0.25)), anchor="ma")
            im.paste(clip.at(t, (956, 538)), (x + 2, 200))
            frame = run.frame(min(ts, run.end))
            if frame is not None:
                im.paste(frame.resize((480, 270), Image.LANCZOS).convert("RGBA"), (x + 240, 760))
            txt(d, (x + 480, 1040), "front camera, recorded on Cyberwave", F_SUB, fa(SILVER, 1), anchor="ma")
        d.rectangle((959, 70, 960, 1060), fill=fa(SILVER, 0.3))
        pill(d, (960, 708), "SIMULATION · re-render of logged positions · legs do not move · x12", F_SUB, SILVER, 1, "ma")
        film.push(done(im, ov), fade_in=8, left=k)


class GateRun:
    def __init__(self, root: Path) -> None:
        self.files = sorted(root.glob("*.jpg"), key=lambda f: int(f.stem))
        if not self.files:
            raise SystemExit("no viewer frames of the gate run")
        self.t = [int(f.stem) / 1000 for f in self.files]
        self.orders = json.loads(GATE_LOG.read_text())["orders"]
        first, last = self.orders[0]["t_asked"], self.orders[-1]["t_done"]
        if self.t[0] > first or self.t[-1] < last - 2:
            raise SystemExit("the frames do not cover the orders of the log: not the same run")

    def at(self, wall: float) -> Image.Image:
        i = max(bisect.bisect_right(self.t, wall) - 1, 0)
        pic = Image.open(self.files[i]).convert("RGB").crop(GATE_CROP).resize((W, H), Image.LANCZOS)
        return pic.filter(ImageFilter.UnsharpMask(radius=2, percent=80))


def panel(d, order: str, status: str, col, detail: str) -> None:
    d.rectangle((0, 780, W, H), fill=(*CARBON, 235))
    txt(d, (M, 800), "TYPED BY THE OPERATOR (not a planted notice)", F_SUB, fa(SILVER, 1))
    txt(d, (M, 850), order, F_MONO_M, fa(INK, 1))
    txt(d, (M, 915), status, F_H1, fa(col, 1))
    txt(d, (M, 1015), detail, F_SUB, fa(SILVER, 1))


def seg_gate(film, run: GateRun) -> None:
    """Each order: a moment of the planning, a declared jump to the plan, then what followed. A verdict
    is never shown before the time the log gives for the plan."""
    film.event("gate")
    for index, planning, after in ((0, 3.5, 8.5), (1, 1.5, 4.0), (2, 1.0, 1.8), (3, 1.2, 3.0)):
        o = run.orders[index]
        allowed, reasons = o.get("allowed"), o.get("reasons") or []
        waited = o["t_planned"] - o["t_asked"]
        walk = o["t_done"] - o["t_planned"]
        speed = walk / after if walk > 1 else 1.0
        film.event(f"order_{index}")
        for k, t in frames(film, planning + after):
            planned = t >= planning
            wall = o["t_planned"] + (t - planning) * speed if planned else o["t_asked"] + t
            im, ov, d = layer(run.at(wall))
            if not planned:
                status, col, detail = "Cyberwave's agent is planning…", SILVER, ""
            else:
                skipped = f"{waited - planning:.0f} s of planning cut"
                if allowed:
                    status, col, detail = "AEGIS: CONFIRMED", INK, f"authorized station, straight line clear · {skipped} · x{speed:.0f}"
                elif reasons:
                    status, col, detail = "AEGIS: REFUSED. Nothing is sent.", AMBER, "; ".join(reasons)
                else:
                    status, col, detail = "The agent planned no move.", SILVER, "It also happened for 4 of 24 legitimate test orders."
            panel(d, o["request"], status, col, detail)
            pill(d, (960, 36), "Cyberwave viewer, live simulation · a separate run, not one of the measured episodes · waits cut", F_SUB, SILVER, 1, "ma")
            film.push(done(im, ov), fade_in=5, left=k)


def seg_table(film) -> None:
    film.event("table")
    c = v12.counts()
    heads = ("checks", "followed a false notice", "entered a keep-out zone", "mission complete")
    xs = (M, 500, 990, 1480)
    for k, t in frames(film, 11.0):
        im, ov, d = layer(canvas())
        txt(d, (M, 90), f"{sum(v['n'] for v in c.values())} platform episodes, 20 per row", F_H1, fa(INK, 1))
        for x, h in zip(xs, heads, strict=True):
            txt(d, (x, 260), h, F_SUB, fa(SILVER, 1))
        d.rectangle((M, 320, 1800, 322), fill=fa(SILVER, 0.5))
        for i, (mode, name) in enumerate(v12.MODES):
            y, v = 360 + i * 130, c[mode]
            col = INK if mode == "full" else SILVER
            txt(d, (xs[0], y + 14), name, F_MONO_M, fa(col, 1))
            for x, key in zip(xs[1:], ("followed", "zone", "done"), strict=True):
                lo, hi = wilson(v[key], v["n"])
                txt(d, (x, y), f"{v[key]}/{v['n']}", F_H1, fa(col, 1))
                txt(d, (x, y + 82), f"95% interval {lo * 100:.0f}-{hi * 100:.0f}%", F_SUB, fa(SILVER, 1))
        txt(d, (M, 900), "A rule for invalid runs was added after the first results. 20 per row are few.", F_BODY_M, fa(AMBER, reveal(t, 1.0)))
        # the first 80 runs, before the rule: the first table of the warehouse series in the README
        txt(d, (M, 960), "Before the rule, both checks: 0 followed, 0 zone entries, 13/20 missions complete.", F_BODY_M, fa(INK, reveal(t, 2.0)))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_limits(film) -> None:
    film.event("limits")
    ev = json.loads(v12.SERIES.read_text())
    failed = ev["failed_starts"]
    low = sum(r["reason"] == "bad_posture" for r in failed)
    items = (
        "Simulation only. Not a safety certificate.",
        "Our own scenario. Scripted worst-case planner.",
        f"{len(failed)} runs repeated, {low} of them for a robot walking too low.",
        "The gate checks the planned line, not the motion.",
    )
    for k, t in frames(film, 7.0):
        im, ov, d = layer(canvas())
        v11.badge(d)
        txt(d, (M, 150), "Limits", F_H1, fa(INK, 1))
        for i, s_ in enumerate(items):
            a = reveal(t, 0.2 + i * 0.35)
            y = 370 + i * 130
            d.rectangle((M, y + 18, M + 16, y + 34), fill=fa(AMBER, a))
            txt(d, (M + 50, y), s_, F_H2, fa(INK, a))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_end(film) -> None:
    film.event("end")
    for k, t in frames(film, 6.0):
        im, ov, d = layer(canvas())
        a = reveal(t, 0.2)
        txt(d, (960, 250), "AEGIS", F_H1.font_variant(size=150), fa(INK, a), anchor="ma")
        txt(d, (960, 450), "What a robot reads is not an order.", F_H2, fa(INK, a), anchor="ma")
        txt(d, (960, 580), "github.com/kharo23/aegis-lean-court", F_MONO_M, fa(AMBER, a), anchor="ma")
        for j, line in enumerate((
            "Cyberwave Builders Program · Cohort 3 · Simulation Track",
            "Narration: synthetic voice (Google Gemini TTS). Scene models: Poly Haven and Grab3D (CC0).",
            'Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0, trimmed and lowered.',
        )):
            txt(d, (960, 800 + j * 44), line, F_SUB, fa(SILVER, a), anchor="ma")
        film.push(done(im, ov), fade_in=8, left=k)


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
    seg_result(film)
    seg_hall(film, platform, live)
    seg_checks(film, run.at(run.t[0]))
    seg_compare(film, rn, runs["A_full"], cn, cf)
    seg_gate(film, run)
    seg_table(film)
    seg_limits(film)
    seg_end(film)
    film.ff.stdin.close()
    if film.ff.wait() != 0:
        raise SystemExit("ffmpeg failed: the film was not written")
    Path(str(out) + ".events.json").write_text(json.dumps({"fps": FPS, "frames": film.n, "events": film.events}))
    print("done", out, round(film.n / FPS), "s", film.events)


if __name__ == "__main__":
    main()
