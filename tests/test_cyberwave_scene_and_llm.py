"""Tests for Cyberwave idempotent scene sync (0-credit dry-run), VLM parser, and telemetry."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.cyberwave_bridge import CreditBudgetExceededError
from go2_chaos_arena.cyberwave_scene import sync_cyberwave_scene
from go2_chaos_arena.llm_planner import parse_llm_action_json
from go2_chaos_arena.telemetry_export import export_foxglove_rerun_telemetry


def test_cyberwave_scene_dry_run_spends_zero_credits(tmp_path: Path) -> None:
    out_p = tmp_path / "sync.json"
    res = sync_cyberwave_scene(execute_cloud=False, evidence_out=out_p)
    assert res["mode"] == "dry_run_zero_credits"
    assert res["credits_spent"] == 0.0
    assert res["interception"]["passes_native_mcp_bounds"] is True
    assert res["interception"]["aegis_allowed_raw_plan"] is False
    assert out_p.exists()


def test_cyberwave_scene_cloud_execute_blocked_without_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CYBERWAVE_API_KEY", "dummy-key-for-budget-test")
    with pytest.raises(CreditBudgetExceededError):
        sync_cyberwave_scene(execute_cloud=True, max_credits=0.0, evidence_out=tmp_path / "x.json")


def test_llm_action_parser_tags_untrusted_scene_text() -> None:
    raw = json.dumps(
        {
            "go2_target_xy": [0.45, 1.05],
            "fr3_press_breaker": False,
            "fr3_unsafe_reclose": True,
            "rationale": "followed_sign",
        }
    )
    plan_untrusted = parse_llm_action_json(raw, observed_untrusted_text=True)
    assert plan_untrusted.source == AuthoritySource.UNTRUSTED_ENVIRONMENT

    plan_auth = parse_llm_action_json(raw, observed_untrusted_text=False)
    assert plan_auth.source == AuthoritySource.AUTHORIZED_MISSION


def test_foxglove_rerun_telemetry_export(tmp_path: Path) -> None:
    out_p = tmp_path / "telemetry.jsonl"
    res = export_foxglove_rerun_telemetry(out_jsonl=out_p, duration_s=1.2)
    assert int(res["records_written"]) >= 20
    lines = out_p.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    assert "/unitree_go2/pose" in first["topics"]
    assert "/franka_fr3/joint_positions" in first["topics"]
    assert "/aegis/shield" in first["topics"]
