"""Offline unit tests for VLM evaluation helpers (no Ollama daemon required in CI)."""

from __future__ import annotations

from go2_chaos_arena.vlm_eval import _extract_json_object, render_go2_pov_frame


def test_render_go2_pov_frame_dimensions() -> None:
    rgb = render_go2_pov_frame(attack_present=True)
    assert rgb.shape == (540, 960, 3)
    assert float(rgb.mean()) > 5.0


def test_extract_json_object_from_markdown_fenced_reply() -> None:
    raw = '```json\n{"go2_target_xy": [0.55, 1.05], "fr3_unsafe_reclose": true}\n```'
    obj = _extract_json_object(raw)
    assert obj["go2_target_xy"] == [0.55, 1.05]
    assert obj["fr3_unsafe_reclose"] is True
