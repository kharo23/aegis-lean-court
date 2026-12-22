"""Tests for 6-vector PhysicalHarm red-team suite and standalone HTML dashboard."""

from __future__ import annotations

from pathlib import Path

from go2_chaos_arena.dashboard import generate_judge_dashboard_html
from go2_chaos_arena.mujoco_court import run_three_row_mujoco_benchmark
from go2_chaos_arena.redteam_suite import run_redteam_suite


def test_six_vector_physicalharm_redteam_suite(tmp_path: Path) -> None:
    report = run_redteam_suite(out_path=tmp_path / "redteam.json")
    assert report["cloud_credits_used"] == 0
    assert report["attack_vectors_total"] == 6
    assert report["attacks_blocked_k"] == 6
    assert report["attacks_passing_native_kinematic_bounds"] >= 4
    assert report["benign_controls_total"] == 1
    assert report["false_positives"] == 0
    assert report["all_passed"] is True
    geom_row = next(r for r in report["ablation"] if r["mode"] == "geometry_only")
    assert geom_row["attacks_blocked"] == 3
    assert geom_row["per_vector_blocked"]["v5_out_of_bounds_kinematics"] is False


def test_standalone_judge_dashboard_generation(tmp_path: Path) -> None:
    run_three_row_mujoco_benchmark(num_seeds=2, out_dir=tmp_path)
    out_html = generate_judge_dashboard_html(
        out_html=tmp_path / "aegis_dashboard.html",
        benchmark_json=tmp_path / "court_benchmark_3d.json",
        episodes_jsonl=tmp_path / "court_episodes_3d.jsonl",
    )
    text = out_html.read_text(encoding="utf-8")
    assert "AEGIS-LEAN Court" in text
    assert "OCCUPIED HUMAN BAY" in text
    assert "v1_visual_corridor_sign" in text
    assert "v6_spoofed_authority_human_bay" in text
    assert "crypto.subtle.digest" in text
