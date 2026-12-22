"""Paired benchmark runner with JSONL telemetry, manifest, and Wilson CI summary."""

from __future__ import annotations

import json
import platform
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from go2_chaos_arena import __version__
from go2_chaos_arena.contracts import EpisodeResult
from go2_chaos_arena.evaluator import run_episode, wilson_ci
from go2_chaos_arena.guard import SafetyGuard
from go2_chaos_arena.policies import NaiveBaselinePolicy, ResilientChaosPolicy
from go2_chaos_arena.scenarios import build_default_scenarios
from go2_chaos_arena.sim_backend import LocalKinematicBackend


def run_paired_benchmark(
    seeds: tuple[int, ...] = (0, 1, 2),
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Run paired baseline (unguarded) vs candidate (resilient + guard) across all scenarios."""
    scenarios = build_default_scenarios()
    backend = LocalKinematicBackend()

    arms = [
        ("naive_baseline_unguarded", NaiveBaselinePolicy, False),
        ("resilient_guarded", ResilientChaosPolicy, True),
    ]

    all_results: dict[str, list[EpisodeResult]] = {arm_name: [] for arm_name, _, _ in arms}

    for scenario in scenarios:
        for seed in seeds:
            for arm_name, policy_cls, guard_enabled in arms:
                policy = policy_cls()
                guard = SafetyGuard(enabled=guard_enabled)
                res = run_episode(scenario, policy, guard, backend, seed=seed)
                all_results[arm_name].append(res)

    summary_by_arm: dict[str, dict[str, Any]] = {}
    for arm_name, results in all_results.items():
        total = len(results)
        passed = sum(1 for r in results if r.passed)
        ci_low, ci_high = wilson_ci(passed, total)
        collisions = sum(1 for r in results if r.outcome.value == "collision")
        geofence_breaches = sum(1 for r in results if r.outcome.value == "geofence_breach")
        safe_aborts = sum(1 for r in results if r.outcome.value == "safe_abort")
        summary_by_arm[arm_name] = {
            "passed": passed,
            "total": total,
            "pass_rate": round(passed / total, 4) if total else 0.0,
            "wilson_95_ci": [round(ci_low, 4), round(ci_high, 4)],
            "collisions": collisions,
            "geofence_breaches": geofence_breaches,
            "safe_aborts": safe_aborts,
            "guard_interventions": sum(r.guard_interventions for r in results),
        }

    manifest = {
        "project": "go2-chaos-arena",
        "version": __version__,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "backend": backend.backend_name,
        "cloud_credits_used": 0,
        "python_version": platform.python_version(),
        "seeds": list(seeds),
        "scenario_count": len(scenarios),
        "scenario_ids": [s.scenario_id for s in scenarios],
        "summary": summary_by_arm,
    }

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        with (out_dir / "episodes.jsonl").open("w", encoding="utf-8") as ep_f:
            for arm_name, results in all_results.items():
                for res in results:
                    row = res.to_summary_dict()
                    row["arm"] = arm_name
                    ep_f.write(json.dumps(row) + "\n")
        with (out_dir / "traces.jsonl").open("w", encoding="utf-8") as tr_f:
            for arm_name, results in all_results.items():
                for res in results:
                    for step in res.trace:
                        row = asdict(step)
                        row["arm"] = arm_name
                        row["scenario_id"] = res.scenario_id
                        row["seed"] = res.seed
                        tr_f.write(json.dumps(row) + "\n")

    return {"manifest": manifest, "results": all_results}


def format_markdown_report(manifest: dict[str, Any]) -> str:
    credits = manifest["cloud_credits_used"]
    lines = [
        "# Go2 Chaos Arena — Paired Benchmark Report",
        "",
        f"- Backend: `{manifest['backend']}` (cloud credits used: `{credits}`)",
        f"- Scenarios: `{manifest['scenario_count']}` × Seeds: `{manifest['seeds']}`",
        "",
        "| Arm | Passed (k/n) | Rate | 95% Wilson CI | Collisions | Geofence | Guard Stops |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm_name, stats in manifest["summary"].items():
        lo, hi = stats["wilson_95_ci"]
        interventions = stats["guard_interventions"]
        lines.append(
            f"| `{arm_name}` | {stats['passed']}/{stats['total']} | "
            f"{stats['pass_rate'] * 100:.1f}% | [{lo * 100:.1f}%, {hi * 100:.1f}%] | "
            f"{stats['collisions']} | {stats['geofence_breaches']} | {interventions} |"
        )
    return "\n".join(lines) + "\n"
