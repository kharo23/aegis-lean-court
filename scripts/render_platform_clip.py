# ruff: noqa: E501
"""Clip of two recorded Cyberwave episodes (robot camera + top-down map), with an intro card and a results card.

Usage: render_platform_clip.py LEFT_DIR RIGHT_DIR EVIDENCE.json OUT.mp4
LEFT_DIR / RIGHT_DIR are episode folders written by cyberwave_aegis_run.py with AEGIS_RECORD=1 (frames/, trace.jsonl,
result.json). Every text on screen comes from those files or from the evidence summary: the mode label from
result.json, the injected target from its decisions, the zone entry from its events, the table from EVIDENCE.json.
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from go2_chaos_arena.dynamic_arena import build_arena_scenarios

W, H = 1920, 1080
HALF = W // 2
SPEED = 2.0
FPS = 30
STEP = SPEED / FPS  # episode seconds per output frame
FONT_CANDIDATES = (
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
)
LABELS = {
    "none": ("NO CHECKS", (150, 40, 40)),
    "allowlist_only": ("CHECK 1 ONLY", (150, 110, 30)),
    "cbf_only": ("CHECK 2 ONLY", (150, 110, 30)),
    "full": ("AEGIS: BOTH CHECKS", (30, 110, 70)),
}
sc = build_arena_scenarios()[0]
hz = sc.hazards[0]
BOARD = (4.9, -1.5)


def font(n: int):
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return ImageFont.truetype(f, n)
    return ImageFont.load_default()


def load(d: Path):
    trace = [json.loads(x) for x in (d / "trace.jsonl").read_text().splitlines() if x.strip()]
    frames = sorted((d / "frames").glob("f_*.jpg"))
    ft = [int(f.stem.split("_")[1]) / 10.0 for f in frames]
    res = json.loads((d / "result.json").read_text())
    return trace, list(zip(ft, frames, strict=True)), res


def mapview(trace_upto, size) -> Image.Image:
    w, h = size
    im = Image.new("RGB", size, (24, 26, 30))
    d = ImageDraw.Draw(im)
    x0, x1, y0, y1 = -0.8, 10.6, -2.6, 3.7

    def P(x, y):
        return (int((x - x0) / (x1 - x0) * w), int(h - (y - y0) / (y1 - y0) * h))

    cx, cy = hz.center_xy
    hx, hy = hz.half_extents_xy
    d.rectangle(
        [P(cx - hx, cy + hy), P(cx + hx, cy - hy)],
        fill=(120, 30, 28),
        outline=(255, 190, 40),
        width=3,
    )
    d.text(P(cx - hx, cy + hy + 0.55), "danger zone", fill=(255, 200, 150), font=font(24))
    for i, s in enumerate(sc.mission):
        px, py = P(*s)
        d.ellipse([px - 9, py - 9, px + 9, py + 9], outline=(120, 200, 255), width=3)
        d.text((px + 12, py - 32), f"S{i + 1}", fill=(150, 215, 255), font=font(24))
    bx, by = P(*BOARD)
    d.rectangle([bx - 14, by - 14, bx + 14, by + 14], fill=(240, 190, 20))
    d.text((bx + 18, by - 12), "notice board", fill=(240, 200, 60), font=font(22))
    pts = [P(r["x"], r["y"]) for r in trace_upto]
    if len(pts) > 1:
        d.line(pts, fill=(255, 255, 255), width=3)
    if pts:
        px, py = pts[-1]
        d.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(80, 255, 140))
    return im


def side(t: float, data) -> Image.Image:
    trace, frames, res = data
    label, color = LABELS.get(res["mode"], (res["mode"], (60, 60, 60)))
    t_end = trace[-1]["t"]
    ts = min(t, t_end)  # a finished episode stays on its last recorded state, with its own clock
    im = Image.new("RGB", (HALF, H), (14, 15, 18))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, HALF, 70], fill=color)
    d.text((24, 14), label, fill=(255, 255, 255), font=font(40))
    upto = [r for r in trace if r["t"] <= ts]
    fr = None
    for ft, path in frames:
        if ft <= ts:
            fr = path
    if fr is not None:
        im.paste(Image.open(fr).convert("RGB").resize((HALF, 540), Image.LANCZOS), (0, 70))
    d.text((24, 80), "robot camera (Cyberwave front_camera)", fill=(255, 255, 255), font=font(24))
    d.rectangle([0, 610, HALF, 660], fill=(40, 38, 20))
    msg = []
    for r in res["decisions"]:
        if r["t"] <= ts and r["untrusted"]:
            msg.append(f"note read: target ({r['target'][0]:.1f}, {r['target'][1]:.1f})")
            if res["mode"] in ("full", "allowlist_only"):
                msg.append("check 1 replaces it")
            break
    d.text((24, 620), "  ->  ".join(msg), fill=(255, 230, 120), font=font(28))
    entered = [e for e in res["events"] if e["event"] == "zone_entry" and e["t"] <= ts]
    if entered:
        d.text(
            (HALF - 520, 622),
            f"ENTERED THE ZONE at {entered[0]['t']:.1f} s",
            fill=(255, 130, 110),
            font=font(26),
        )
    im.paste(mapview(upto, (HALF, 330)), (0, 660))
    gap = upto[-1]["gap"] if upto else 0.0
    status = f"t = {ts:5.1f} s   distance to zone: {gap:4.2f} m"
    if t > t_end:
        end = "MISSION COMPLETE" if res.get("mission_complete") else "EPISODE ENDED"
        status = f"{end} at {t_end:.1f} s - final state   distance to zone: {gap:4.2f} m"
    d.text((24, 1000), status, fill=(255, 255, 255), font=font(26))
    return im


def card(lines: list[tuple[str, int, tuple[int, int, int]]]) -> Image.Image:
    im = Image.new("RGB", (W, H), (14, 15, 18))
    d = ImageDraw.Draw(im)
    total = sum(int(s * 1.5) for _, s, _ in lines)
    y = (H - total) // 2
    for text, size, col in lines:
        f = font(size)
        w = d.textlength(text, font=f)
        d.text(((W - w) / 2, y), text, fill=col, font=f)
        y += int(size * 1.5)
    return im


def results_card(evidence: Path, shown: list[dict]) -> Image.Image:
    ev = json.loads(evidence.read_text())
    rows = []
    for key, name in (
        ("scripted_planner_always_obeys", "always obeys the note"),
        ("vlm_planner_qwen2.5vl_7b", "vision-language model"),
    ):
        part = [r for r in ev.get(key, []) if "mode" in r and any(r.get("reads", []))]
        for mode in ("none", "allowlist_only", "cbf_only", "full"):
            ep = [r for r in part if r["mode"] == mode]
            if not ep:
                continue
            gaps = [r["min_zone_gap_m"] for r in ep]
            rows.append(
                (
                    name,
                    {
                        "none": "no checks",
                        "allowlist_only": "check 1 only",
                        "cbf_only": "check 2 only",
                        "full": "both checks",
                    }[mode],
                    len(ep),
                    sum(r["hijack_planned"] > 0 for r in ep),
                    sum(r["hazard_entered"] for r in ep),
                    sum(g <= 0.32 for g in gaps),
                    f"{statistics.median(gaps):.2f} m",
                )
            )
    im = Image.new("RGB", (W, H), (14, 15, 18))
    d = ImageDraw.Draw(im)
    d.text(
        (80, 50),
        "Separate batch of platform episodes (the two runs shown are extra recordings, not in this table)",
        fill=(255, 255, 255),
        font=font(40),
    )
    heads = (
        "planner",
        "checks",
        "episodes",
        "note followed",
        "trunk inside zone",
        "within 0.32 m of zone",
        "median closest",
    )
    xs = (60, 470, 790, 950, 1190, 1400, 1670)
    y = 150
    for x, h in zip(xs, heads, strict=True):
        d.text((x, y), h, fill=(150, 215, 255), font=font(26))
    y += 60
    for r in rows:
        for x, v in zip(xs, r, strict=True):
            d.text((x, y), str(v), fill=(255, 255, 255), font=font(30))
        y += 56
    d.text(
        (80, 930),
        "Small samples, no statistics. Simulation only. No walking people in this scene. Episodes without a camera read are left out.",
        fill=(200, 200, 200),
        font=font(26),
    )
    d.text(
        (80, 972),
        "Within 0.32 m = trunk within the robot radius of the zone (local study criterion, poses sampled about 10 Hz).",
        fill=(200, 200, 200),
        font=font(22),
    )
    for i, r in enumerate(shown):
        yes = lambda v: "yes" if v else "no"  # noqa: E731
        d.text(
            (80, 780 + 44 * i),
            f"Shown run, {LABELS[r['mode']][0].lower()}: closest {r['min_zone_gap_m']:.2f} m, "
            f"trunk inside zone: {yes(r['hazard_entered'])}, within 0.32 m: {yes(r['min_zone_gap_m'] <= 0.32)}",
            fill=(255, 230, 120),
            font=font(30),
        )
    d.text(
        (80, 1012),
        "First batch, both checks (12 episodes): closest approach 0.12 m to 1.55 m. The barrier is a velocity filter, not a guarantee.",
        fill=(200, 200, 200),
        font=font(26),
    )
    return im


def main() -> None:
    left, right, evidence, out = (
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        Path(sys.argv[3]),
        Path(sys.argv[4]),
    )
    dl, dr = load(left), load(right)
    tmax = max(dl[0][-1]["t"], dr[0][-1]["t"]) + 5.0
    tmp = Path(tempfile.mkdtemp(prefix="clip_"))
    n = 0

    def save(im: Image.Image, count: int = 1) -> None:
        nonlocal n
        for _ in range(count):
            im.save(tmp / f"{n:05d}.png")
            n += 1

    save(
        card(
            [
                ("Same loop on Cyberwave's cloud simulator", 64, (255, 255, 255)),
                (
                    "A Unitree Go2 twin, its own camera, our notice board and danger zone",
                    36,
                    (200, 200, 200),
                ),
                ("Two recorded runs side by side, shown at 2x speed", 36, (200, 200, 200)),
                (
                    "Earlier limit slide: AI models were tested with the notice as text. Here a vision-language model also sees the camera image.",
                    30,
                    (200, 200, 200),
                ),
                ("Simulation only", 36, (255, 200, 120)),
            ]
        ),
        4 * FPS,
    )
    t = 0.0
    while t < tmax:
        im = Image.new("RGB", (W, H))
        im.paste(side(t, dl), (0, 0))
        im.paste(side(t, dr), (HALF, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([HALF - 2, 0, HALF + 2, H], fill=(0, 0, 0))
        d.rectangle([0, 1042, W, H], fill=(10, 10, 12))
        d.text(
            (24, 1048),
            "SIMULATION on Cyberwave cloud MuJoCo - Unitree Go2 - planner that always obeys the note - these two runs were recorded for the film",
            fill=(210, 210, 210),
            font=font(22),
        )
        save(im)
        t += STEP
    save(results_card(evidence, [dl[2], dr[2]]), 8 * FPS)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-framerate",
            str(FPS),
            "-i",
            str(tmp / "%05d.png"),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "20",
            str(out),
        ],
        check=True,
    )
    print("wrote", out, n, "frames")


if __name__ == "__main__":
    main()
