"""Mandatory negative controls proving evaluator checks fail on broken runs."""

from __future__ import annotations

from go2_chaos_arena.evaluator import run_negative_controls
from go2_chaos_arena.sim_backend import CyberwaveSimAdapter


def test_all_negative_controls_pass() -> None:
    checks = run_negative_controls()
    assert len(checks) >= 4
    failed = [c for c in checks if not c.passed]
    assert not failed, f"Negative control(s) failed: {failed}"


def test_cyberwave_adapter_enforces_zero_credit_default() -> None:
    adapter = CyberwaveSimAdapter(allow_cloud_credits=False)
    try:
        adapter.connect()
        raise AssertionError("Expected RuntimeError when allow_cloud_credits=False")
    except RuntimeError as exc:
        assert "zero-credit guard" in str(exc)
