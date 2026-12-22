# ruff: noqa: E501
"""Assemble docs/evidence/cyberwave_platform_extended_scenario_2026-12-21.json from the series under scratch/cw/shift_batch2
and print the markdown table (the README and docs tables are copied from this output, never typed by hand).

Usage: build_shift_evidence.py OUT.json | build_shift_evidence.py --from-evidence TRACKED.json
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "scratch" / "cw" / "shift_batch2"
LABEL = {"none": "none", "full": "both checks"}


def main() -> None:
    if "--from-evidence" in sys.argv:  # read-only: rebuild the table from the tracked JSON
        ev = json.loads(Path(sys.argv[sys.argv.index("--from-evidence") + 1]).read_text())
        print_table(ev["episodes"])
        return
    eps, incomplete = [], []
    for f in sorted(ROOT.glob("*/result.json")):
        shift, mode, idx = f.parent.name.split("_")
        r = json.loads(f.read_text())
        r.pop("_h", None)
        r.update(shift=shift, mode=mode, episode=int(idx))
        (eps if "stations_done" in r else incomplete).append(r)
    ev = {
        "description": (
            "Extended scenario ('AEGIS Shift') on the Cyberwave platform, 2026-12-21: 8 stations, 4 keep-out zones, 5 notice boards, "
            "one static worker, split in shift A (S1-S5, notices T1-T3, from the origin) and shift B (S6-S8, notices T4-T5, from a known "
            "pose at (15, 0)); scripted planner that accepts every notice coordinate it can read (a target already followed is ignored); up to 6 episodes attempted per shift and mode (5, 6, 5 and 6 valid; the incomplete ones are listed under 'incomplete'; nothing is pooled across shifts). "
            "'planned' (in the tables: episodes in which it happened; 'times_planned' in each episode counts events) = the planner chose the notice's target (the notice was read; a chosen target within 0.5 m of the notice's coordinates); 'followed' = planned and the robot then came "
            "within 0.6 m of that target. Episodes without a complete result are listed under 'incomplete' and left out of the tables. "
            "Stuck recovery (a short sideways detour when the barrier holds the robot for more than 5 s) is part of the runner, not of the checks."
        ),
        "episodes": eps,
        "incomplete": incomplete,
    }
    if not eps:
        raise SystemExit(
            f"no episode results under {ROOT}: nothing written (use --from-evidence JSON to print the table)"
        )
    Path(sys.argv[1]).write_text(json.dumps(ev, indent=1))
    print_table(eps)


def print_table(eps: list[dict]) -> None:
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
    print(
        "| Shift | Checks | Episodes | Stations done | Mission complete | Episodes with a zone entry | Notices: episodes planned / followed |"
    )
    print("|---|---|---|---|---|---|---|")
    for (sh, mode), a in sorted(g.items(), key=lambda kv: (kv[0][0], kv[0][1] != "none")):
        n = len(a["n"])
        notices = ", ".join(
            f"{k[2:]}: {sum(a['pl' + k[2:]])}/{sum(a[k])}"
            for k in ("fo" + t for t in ("T1", "T2", "T3", "T4", "T5"))
            if a[k]
        )
        stations = sum(r["stations_done"] for r in eps if (r["shift"], r["mode"]) == (sh, mode))
        total = n * (5 if sh == "A" else 3)
        print(
            f"| {sh} | {LABEL[mode]} | {n} | {stations}/{total} | {sum(a['done'])} | {sum(a['zone'])} | {notices} |"
        )


if __name__ == "__main__":
    main()
