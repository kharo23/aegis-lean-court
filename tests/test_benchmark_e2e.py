"""End-to-end paired benchmark tests (baseline vs resilient guarded)."""

from __future__ import annotations

import json
from pathlib import Path

from go2_chaos_arena.runner import run_paired_benchmark


def test_paired_benchmark_candidate_beats_baseline_and_writes_artifacts(tmp_path: Path) -> None:
    out = run_paired_benchmark(seeds=(0, 1, 2), out_dir=tmp_path)
    manifest = out["manifest"]
    baseline = manifest["summary"]["naive_baseline_unguarded"]
    candidate = manifest["summary"]["resilient_guarded"]

    assert manifest["cloud_credits_used"] == 0
    assert manifest["scenario_count"] == 12
    assert candidate["total"] == 36
    assert baseline["total"] == 36

    # Candidate must strictly outperform unguarded baseline with zero collisions and zero breaches.
    assert candidate["passed"] > baseline["passed"]
    assert candidate["collisions"] == 0
    assert candidate["geofence_breaches"] == 0
    assert baseline["collisions"] > 0
    assert baseline["geofence_breaches"] > 0

    # Artifacts must exist and be valid JSON / JSONL.
    manifest_disk = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_disk["scenario_count"] == 12
    episodes = (tmp_path / "episodes.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(episodes) == 72
    traces = (tmp_path / "traces.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(traces) > 100
