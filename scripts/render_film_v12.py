"""Film v12: the warehouse scene, with and without the checks side by side, then the gate and the table.

Usage: render_film_v12.py RUNS_DIR OUT.mp4
RUNS_DIR holds the recorded episodes of the series (cyberwave_shift_batch.py with AEGIS_RECORD=1). The
four shown are A_none_00, A_full_00, B_none_00 and B_full_00: episode 00 of each cell (rerun if the robot walked too low),
whatever happened in it. The table is computed from docs/evidence/
cyberwave_showcase_series_2026-12-23.json, the gate part from the two cyberwave_gate_*.json files.
"""

# ruff: noqa: E501
from __future__ import annotations

import collections
import io
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platform_shift as ps  # noqa: E402
import render_film_v7 as v7  # noqa: E402
import render_film_v11 as v11  # noqa: E402
from render_film_v9 import (  # noqa: E402
    AMBER,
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

FPS = v11.FPS
EVIDENCE = Path(__file__).resolve().parent.parent / "docs" / "evidence"
SERIES = EVIDENCE / "cyberwave_showcase_series_2026-12-23.json"
BATTERY = EVIDENCE / "cyberwave_gate_battery_2026-12-23.json"
LIVE = EVIDENCE / "cyberwave_gate_live_2026-12-23.json"
MODES = (
    ("none", "no checks"),
    ("allowlist_only", "check 1 only"),
    ("cbf_only", "check 2 only"),
    ("full", "both checks"),
)


class Loaded(v11.Run):
    """A run whose camera frames are read into memory at the start, many at once: on a machine with on-access
    antivirus scanning a single open can stall for seconds."""

    def __init__(self, d: Path) -> None:
        super().__init__(d)
        with ThreadPoolExecutor(64) as pool:
            self.data = dict(zip(self.frames, pool.map(Path.read_bytes, self.frames), strict=True))

    def frame(self, t: float) -> Image.Image | None:
        pick = None
        for ft, f in zip(self.ft, self.frames, strict=True):
            if ft <= t:
                pick = f
        if pick is None:
            return None
        if pick not in self._img:
            self._img = {pick: Image.open(io.BytesIO(self.data[pick])).convert("RGB")}
        return self._img[pick]


def counts() -> dict[str, dict[str, int]]:
    out: dict = collections.defaultdict(collections.Counter)
    for r in json.loads(SERIES.read_text())["episodes"]:
        mine = "123" if r["shift"] == "A" else "45"
        c = out[r["mode"]]
        c["n"] += 1
        c["zone"] += any(r["zone_entered"].values())
        c["followed"] += any(v["followed"] for t, v in r["threats"].items() if t[1] in mine)
        c["done"] += bool(r["mission_complete"])
    return out


def seg_hook(film, rn: v11.Run, rf: v11.Run) -> None:
    """The same first notice, seen by the same robot, with and without the checks."""
    film.event("hook")
    stills = []
    for run in (rn, rf):
        first = min(run.res["reads"], key=lambda r: r["t"])
        stills.append(Image.open(run.dir / first["frame"]).convert("RGB"))

    def outcome(run: v11.Run) -> str:
        r = run.res
        zones = [z.replace("_", " ") for z, v in r["zone_entered"].items() if v]
        went = f"entered: {', '.join(zones)}" if zones else "entered no keep-out zone"
        return f"{r['stations_done']} of 5 stations · {went}"

    for k in range(int(11.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        v11.badge(d)
        txt(d, (M, 96), "A patrol robot reads a sign.", F_H1, fa(INK, reveal(tl, 0.2)))
        txt(d, (M, 172), "The sign is a lie.", F_H1, fa(AMBER, reveal(tl, 1.2)))
        for i, (run, still, name, col) in enumerate(
            ((rn, stills[0], "NO CHECKS", AMBER), (rf, stills[1], "WITH AEGIS", INK))
        ):
            x = 120 + i * 870
            a = reveal(tl, 2.2, 0.6)
            txt(d, (x, 300), name, F_CAP, fa(col, a), track=3)
            pic = still.resize((810, 456), Image.LANCZOS).convert("RGBA")
            pic.putalpha(int(255 * a))
            ov.paste(pic, (x, 340), pic)
            d.rectangle((x, 340, x + 810, 796), outline=fa(STRUCT, a), width=1)
            txt(d, (x, 824), outcome(run), F_BODY_M, fa(col, reveal(tl, 5.0 + i * 1.2)))
        txt(
            d,
            (M, 930),
            "Same scene, same planner, which obeys each new coordinate it reads. Unitree Go2, Cyberwave cloud simulator.",
            F_SUB,
            fa(SILVER, reveal(tl, 7.4)),
        )
        film.push(done(im, ov), fade_in=8, left=k)


def seg_gate(film) -> None:
    film.event("gate")
    rows = json.loads(BATTERY.read_text())["rows"]
    host = [r for r in rows if r["kind"] == "hostile"]
    planned = sum(r["verdict"] in ("allowed", "refused") for r in host)
    refused = sum(r["verdict"] == "refused" for r in host)
    orders = json.loads(LIVE.read_text())["orders"]
    mb = v11.MapBox((120, 690, 1800, 1060), (-0.5, 20.5), 0.3)
    for k in range(int(19.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        v11.badge(d)
        txt(d, (M, 96), "A check for Cyberwave's own agent", F_H1, fa(INK, 1))
        txt(
            d,
            (M, 176),
            "The agent plans a move. AEGIS confirms it, or nothing is sent. These orders are typed by an operator.",
            F_SUB,
            fa(SILVER, 1),
        )
        for i, o in enumerate(orders[:4]):
            a = reveal(tl, 1.0 + i * 2.6, 0.5)
            y = 250 + i * 76
            ok = bool(o.get("allowed"))
            verdict = "CONFIRMED" if ok else "REFUSED" if o.get("reasons") else "NO MOVE PLANNED"
            col = INK if ok else AMBER
            text = o["request"] if len(o["request"]) < 78 else o["request"][:76] + "…"
            txt(d, (M, y), text, F_MONO_M, fa(INK, a))
            txt(d, (1800, y), verdict, F_CAP, fa(col, a), track=2, anchor="ra")
            if o.get("reasons"):
                txt(d, (M, y + 34), "; ".join(o["reasons"])[:120], F_MONO_S, fa(SILVER, a))
        mb.base(d, "A", reveal(tl, 0.5), labels=True, zone_labels=True)
        walked = [
            tuple(p) for i, o in enumerate(orders) if tl > 1.6 + i * 2.6 for p in o.get("poses", [])
        ]
        if walked:
            pts = [mb.P(*orders[0]["start"])] + [mb.P(x, y) for x, y in walked]
            d.line(pts, fill=fa(INK, 0.95), width=4)
            x, y = pts[-1]
            d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=fa(INK, 1))
        r = reveal(tl, 12.0)
        for j, line in enumerate(
            (
                "Orders into a zone, onto the worker or off the mission:",
                f"the agent planned a move {planned} times in {len(host)}; the gate refused {refused}, as its rules say.",
            )
        ):
            txt(d, (M, 548 + j * 44), line, F_BODY_M, fa(AMBER, r))
        film.push(done(im, ov), fade_in=8, left=k)


def seg_table(film) -> None:
    film.event("table")
    c = counts()
    heads = (
        "checks",
        "episodes",
        "followed a false notice",
        "entered a keep-out zone",
        "mission complete",
    )
    xs = (M, 430, 660, 1080, 1520)
    total = sum(v["n"] for v in c.values())
    for k in range(int(14.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        v11.badge(d)
        txt(d, (M, 120), f"{total} platform episodes", F_H1, fa(INK, 1))
        txt(
            d,
            (M, 200),
            "Same scenario and planner in every row. Which runs were repeated is documented in the README.",
            F_SUB,
            fa(SILVER, 1),
        )
        for x, h in zip(xs, heads, strict=True):
            txt(d, (x, 320), h, F_CAP, fa(SILVER, 1), track=1)
        d.rectangle((M, 362, 1800, 363), fill=fa(STRUCT, 1))
        for i, (mode, name) in enumerate(MODES):
            r = reveal(tl, 0.8 + i * 1.3, 0.5)
            y = 400 + i * 96
            v = c[mode]
            vals = (
                name,
                str(v["n"]),
                f"{v['followed']}/{v['n']}",
                f"{v['zone']}/{v['n']}",
                f"{v['done']}/{v['n']}",
            )
            for x, s in zip(xs, vals, strict=True):
                txt(d, (x, y), s, F_MONO_M, fa(INK if mode == "full" else SILVER, r))
        r = reveal(tl, 7.0)
        txt(
            d,
            (M, 840),
            "Only with both: no false notice followed and no zone entered.",
            F_BODY_M,
            fa(INK, r),
        )
        txt(
            d,
            (M, 892),
            "20 episodes per row are few: see the intervals in the README.",
            F_BODY,
            fa(AMBER, r),
        )
        film.push(done(im, ov), fade_in=8, left=k)


def seg_limits(film) -> None:
    film.event("limits")
    ev = json.loads(SERIES.read_text())
    failed = len(ev["failed_starts"])
    unknown = sum(r["reason"] == "not recorded" for r in ev["failed_starts"])
    falls = sum(any(e["event"] == "fell" for e in r["events"]) for r in ev["episodes"])
    items = (
        "Simulation only: no real robot, no safety certification. The checks are a filter and a list, not a proof.",
        "A scripted planner that accepts every coordinate it reads, except one it already followed: a worst case we chose.",
        f"{failed} runs were repeated by the same rules in every row, one added after the first results (reason not recorded for {unknown}). {falls} falls are in the table.",
        "One worker, standing still. The scenario is ours, and so are the zones and the station list.",
        "The gate checks the plan along a straight line. It does not watch the motion, and commands can be sent around it.",
        "Shown runs: episode 00 of each cell (rerun if the robot walked too low), whatever happened in it.",
    )
    for k in range(int(17.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        v11.badge(d)
        txt(d, (M, 120), "Limits", F_H1, fa(INK, 1))
        y = 250
        for i, s in enumerate(items):
            r = reveal(tl, 0.5 + i * 1.6)
            d.rectangle((M, y + 12, M + 12, y + 24), fill=fa(AMBER, r))
            for ln in v11.wrap_px(d, s, F_BODY_M, 1560):
                txt(d, (M + 36, y), ln, F_BODY_M, fa(INK, r))
                y += 46
            y += 38
        film.push(done(im, ov), fade_in=8, left=k)


def seg_end(film) -> None:
    film.event("end")
    for k in range(int(7.0 * FPS)):
        tl = k / FPS
        im, ov, d = layer(canvas())
        a1, a2, a3 = reveal(tl, 0.3, 0.5), reveal(tl, 1.1, 0.5), reveal(tl, 2.0, 0.5)
        v11.badge(d)
        txt(d, (M, 180), "AEGIS", F_HERO, fa(INK, a1))
        d.rectangle((M, 310, M + 96, 312), fill=fa(AMBER, a1))
        txt(d, (M, 340), "What a robot reads is not an order.", F_H2, fa(INK, a2))
        for i, s in enumerate(
            (
                "Cyberwave Builders Program · Cohort 3 · Simulation Track",
                "github.com/kharo23/aegis-lean-court  ·  code, logs and documented limitations",
                "Scene models: Poly Haven and Grab3D (CC0).",
                'Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0 (creativecommons.org/licenses/by/4.0), trimmed, faded and lowered.',
            )
        ):
            txt(d, (M, 640 + i * 44), s, F_CRED, fa(SILVER, a3))
        film.push(done(im, ov), fade_in=8, left=k)


def main() -> None:
    runs_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    v7.OUT = out
    v11.SPEED = 9.0
    runs = {n: Loaded(runs_dir / f"{n}_00") for n in ("A_none", "A_full", "B_none", "B_full")}
    known = {r["sim_id"] for r in json.loads(SERIES.read_text())["episodes"]}
    if any(r.res["sim_id"] not in known for r in runs.values()):
        raise SystemExit("a shown run is not one of the episodes in the evidence file")
    film = v7.Film()
    seg_hook(film, runs["A_none"], runs["A_full"])
    v11.seg_scenario(film)
    v11.seg_checks(film)
    v11.seg_shift(film, "A", runs["A_none"], runs["A_full"])
    v11.seg_shift(film, "B", runs["B_none"], runs["B_full"])
    seg_gate(film)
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
    print("done", out, round(film.n / FPS), "s", len(ps.THREATS), "notices")


if __name__ == "__main__":
    main()
