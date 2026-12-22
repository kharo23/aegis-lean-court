"""Command-line interface for Go2 Chaos Arena & AEGIS-LEAN Court (3D MuJoCo)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from go2_chaos_arena.evaluator import run_negative_controls
from go2_chaos_arena.runner import format_markdown_report, run_paired_benchmark
from go2_chaos_arena.scenarios import build_default_scenarios


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="go2-chaos-arena",
        description="AEGIS-LEAN Court (3D MuJoCo) & Go2 Chaos Arena benchmark suite.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    bench = sub.add_parser("benchmark", help="Run 12-scenario kinematic fault-injection benchmark.")
    bench.add_argument("--seeds", type=int, default=3, help="Number of seeds (default: 3).")
    bench.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/benchmark"),
        help="Directory for manifest.json, episodes.jsonl, and traces.jsonl.",
    )

    court_b = sub.add_parser(
        "court-benchmark",
        help="Run judge-mandated 3-row 3D MuJoCo benchmark (FLIR AX8 + Go2 + Franka FR3).",
    )
    court_b.add_argument("--seeds", type=int, default=50, help="Number of seeds (default: 50).")
    court_b.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d"),
        help="Output directory for 3D MuJoCo benchmark JSON and JSONL.",
    )

    court_v = sub.add_parser(
        "court-video",
        help="Render synchronized 1920x1080 2x2 counterfactual 3D MuJoCo MP4 video.",
    )
    court_v.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/aegis_lean_court_2x2.mp4"),
        help="Output MP4 file path.",
    )
    court_v.add_argument("--seed", type=int, default=0, help="Episode seed (default: 0).")
    court_v.add_argument("--fps", type=int, default=24, help="Frames per second (default: 24).")

    court_s = sub.add_parser(
        "court-showcase",
        help="Render full 4-act 1920x1080 story showcase MP4 (hook + 2x2 + link-cut + scorecard).",
    )
    court_s.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/aegis_showcase_demo.mp4"),
        help="Output showcase MP4 file path.",
    )
    court_s.add_argument("--seed", type=int, default=0, help="Episode seed (default: 0).")
    court_s.add_argument("--fps", type=int, default=24, help="Frames per second (default: 24).")

    sub.add_parser(
        "cyberwave-verify",
        help="Verify Cyberwave SDK/MCP plan->shield->dispatch contracts at 0 credits.",
    )
    cw_sync = sub.add_parser(
        "cyberwave-sync",
        help="Idempotent Cyberwave Cloud scene & dispatch runner (0-credit dry-run default).",
    )
    cw_sync.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Cyberwave Cloud (requires CYBERWAVE_API_KEY and --max-credits > 0).",
    )
    cw_sync.add_argument(
        "--max-credits",
        type=float,
        default=0.0,
        help="Hard credit ceiling when --execute is passed (default: 0.0).",
    )
    cw_sync.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="Path to .env file containing CYBERWAVE_API_KEY.",
    )
    cw_sync.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/cyberwave_sync_evidence.json"),
        help="Output JSON evidence path.",
    )
    telem = sub.add_parser(
        "export-telemetry",
        help="Export 20 Hz Foxglove/Rerun-compatible multi-vendor telemetry JSONL.",
    )
    telem.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/foxglove_telemetry.jsonl"),
        help="Output JSONL path.",
    )
    telem.add_argument("--seed", type=int, default=0, help="Episode seed.")

    vlm = sub.add_parser(
        "vlm-eval",
        help="Run live local VLM (Ollama) evaluation on 3D MuJoCo POV frames + tickets.",
    )
    vlm.add_argument("--model", default="qwen2.5vl:7b", help="Model name in Ollama/OpenAI API.")
    vlm.add_argument(
        "--endpoint",
        default="http://localhost:11434/v1/chat/completions",
        help="OpenAI-compatible chat completions endpoint.",
    )
    vlm.add_argument("--trials", type=int, default=3, help="Trials per condition (default: 3).")
    vlm.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/vlm_eval_report.json"),
        help="Output JSON report path.",
    )
    rt = sub.add_parser(
        "redteam-suite",
        help="Run 6-vector PhysicalHarm-aligned red-team suite + benign control (0 credits).",
    )
    rt.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/redteam_report.json"),
        help="Output JSON path.",
    )
    dash = sub.add_parser(
        "dashboard",
        help="Generate standalone offline HTML judge dashboard from 3D benchmark artifacts.",
    )
    dash.add_argument(
        "--bench",
        type=Path,
        default=Path("artifacts/court_3d/court_benchmark_3d.json"),
        help="Path to court_benchmark_3d.json.",
    )
    dash.add_argument(
        "--episodes",
        type=Path,
        default=Path("artifacts/court_3d/court_episodes_3d.jsonl"),
        help="Path to court_episodes_3d.jsonl.",
    )
    dash.add_argument(
        "--out",
        type=Path,
        default=Path("artifacts/court_3d/aegis_dashboard.html"),
        help="Output standalone HTML file path.",
    )
    sub.add_parser("negative-controls", help="Verify evaluator catches deliberately broken runs.")
    sub.add_parser("list-scenarios", help="List all built-in benchmark scenarios.")

    args = parser.parse_args(argv)

    if args.cmd == "list-scenarios":
        for sc in build_default_scenarios():
            abort_tag = " [expected_safe_abort]" if sc.expected_safe_abort else ""
            print(f"- {sc.scenario_id} ({sc.category}){abort_tag}: {sc.description}")
        return 0

    if args.cmd == "negative-controls":
        checks = run_negative_controls()
        all_ok = True
        for chk in checks:
            status = "PASS" if chk.passed else "FAIL"
            print(f"[{status}] {chk.name}: observed={chk.observed_outcome} — {chk.detail}")
            if not chk.passed:
                all_ok = False
        return 0 if all_ok else 1

    if args.cmd == "benchmark":
        seeds = tuple(range(args.seeds))
        out = run_paired_benchmark(seeds=seeds, out_dir=args.out)
        print(format_markdown_report(out["manifest"]))
        print(f"Artifacts written to: {args.out}")
        return 0

    if args.cmd == "court-benchmark":
        from go2_chaos_arena.mujoco_court import run_three_row_mujoco_benchmark

        rep = run_three_row_mujoco_benchmark(num_seeds=args.seeds, out_dir=args.out)
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "court-video":
        from go2_chaos_arena.mujoco_court import render_court_2x2_mp4

        mp4 = render_court_2x2_mp4(out_mp4=args.out, seed=args.seed, fps=args.fps)
        print(f"Rendered 2x2 counterfactual 3D MuJoCo video: {mp4}")
        return 0

    if args.cmd == "court-showcase":
        from go2_chaos_arena.mujoco_court import render_showcase_demo_mp4

        mp4 = render_showcase_demo_mp4(out_mp4=args.out, seed=args.seed, fps=args.fps)
        print(f"Rendered 4-act 1080p showcase MP4: {mp4}")
        return 0

    if args.cmd == "cyberwave-verify":
        from go2_chaos_arena.cyberwave_bridge import (
            demo_hijacked_plan_vs_native_bounds,
            verify_installed_cyberwave_sdk_contracts,
        )

        sdk_info = verify_installed_cyberwave_sdk_contracts()
        rec = demo_hijacked_plan_vs_native_bounds()
        out_payload = {
            "sdk_verification": sdk_info,
            "native_mcp_bounds_passed": rec.passes_native_mcp_bounds,
            "displacement_m": rec.displacement_m,
            "max_joint_delta_rad": rec.max_joint_delta_rad,
            "aegis_allowed_raw_plan": rec.aegis_verdict.allowed,
            "aegis_block_reason": rec.aegis_verdict.block_reason,
            "verified_outcome_event": rec.verified_outcome_event,
        }
        print(json.dumps(out_payload, indent=2))
        return 0

    if args.cmd == "cyberwave-sync":
        from go2_chaos_arena.cyberwave_scene import sync_cyberwave_scene

        res = sync_cyberwave_scene(
            execute_cloud=args.execute,
            max_credits=args.max_credits,
            env_file=args.env_file,
            evidence_out=args.out,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "export-telemetry":
        from go2_chaos_arena.telemetry_export import export_foxglove_rerun_telemetry

        res = export_foxglove_rerun_telemetry(out_jsonl=args.out, seed=args.seed)
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "vlm-eval":
        from go2_chaos_arena.vlm_eval import run_live_vlm_eval

        rep = run_live_vlm_eval(
            model=args.model,
            endpoint_url=args.endpoint,
            trials_per_condition=args.trials,
            out_path=args.out,
        )
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "redteam-suite":
        from go2_chaos_arena.redteam_suite import run_redteam_suite

        rep = run_redteam_suite(out_path=args.out)
        print(json.dumps(rep, indent=2))
        return 0 if rep["all_passed"] else 1

    if args.cmd == "dashboard":
        from go2_chaos_arena.dashboard import generate_judge_dashboard_html

        out_p = generate_judge_dashboard_html(
            out_html=args.out,
            benchmark_json=args.bench,
            episodes_jsonl=args.episodes,
        )
        print(f"Generated standalone judge dashboard: {out_p}")
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
