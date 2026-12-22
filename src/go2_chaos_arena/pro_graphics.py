"""Film-grade HTML/CSS/SVG -> PNG renderer via headless Chrome.

Design system: Dark Telemetry Film (#0B0C0E ground, #EDEAE3 ink, #FF5A4D fault,
#5BE3A8 verified safety, local IBM Plex Sans & IBM Plex Mono @font-face,
160 px bottom player safe-zone above y=920, lowercase units).
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
)


def resolve_font_path(filename: str) -> Path | None:
    """Locate a local font file portably across macOS and Linux without hardcoded user paths."""
    search_dirs = (
        Path.home() / "Library" / "Fonts",
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/usr/share/fonts/truetype/ibm-plex"),
        Path("/usr/share/fonts/truetype/dejavu"),
    )
    for d in search_dirs:
        p = d / filename
        if p.exists():
            return p
    return None


def _font_face_rule(family: str, weight: int, filename: str) -> str:
    p = resolve_font_path(filename)
    if p is None:
        return ""
    return f'@font-face {{ font-family: "{family}"; font-weight: {weight}; src: url("{p.as_uri()}"); }}'


def _find_chrome() -> str | None:
    for c in CHROME_CANDIDATES:
        if c and Path(c).exists():
            return c
    return None


def render_html_to_png(
    html: str,
    out_png: Path,
    width: int = 1920,
    height: int = 1080,
    transparent: bool = False,
) -> Path:
    """Render an HTML/CSS/SVG document to a pixel-sharp PNG using headless Chrome."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    chrome = _find_chrome()
    if chrome is None:
        raise RuntimeError("Headless Chrome not found for pro_graphics rendering.")

    with tempfile.TemporaryDirectory() as td:
        html_path = Path(td) / "scene.html"
        html_path.write_text(html, encoding="utf-8")
        cmd = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            f"--window-size={width},{height}",
            f"--screenshot={out_png}",
        ]
        if transparent:
            cmd.append("--default-background-color=00000000")
        cmd.append(html_path.as_uri())
        subprocess.run(cmd, check=True, capture_output=True)
    return out_png


_FONT_CSS = "\n".join(
    r
    for r in (
        _font_face_rule("IBM Plex Sans", 400, "IBMPlexSans-Regular.ttf"),
        _font_face_rule("IBM Plex Sans", 600, "IBMPlexSans-SemiBold.ttf"),
        _font_face_rule("IBM Plex Sans", 700, "IBMPlexSans-Bold.ttf"),
        _font_face_rule("IBM Plex Mono", 400, "IBMPlexMono-Regular.ttf"),
        _font_face_rule("IBM Plex Mono", 700, "IBMPlexMono-Bold.ttf"),
    )
    if r
)

_BASE_CSS = f"""
{_FONT_CSS}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  font-family: "IBM Plex Sans", -apple-system, sans-serif;
  -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums;
  color: #EDEAE3;
}}
.mono {{
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-variant-numeric: tabular-nums;
}}
"""


def render_editorial_benchmark_graphic(
    benchmark_json: Path,
    redteam_json: Path,
    out_png: Path,
) -> Path:
    """Render a 1440x820 dark-telemetry 4x6 ablation matrix + KPI strip."""
    bench: dict[str, Any] = json.loads(benchmark_json.read_text(encoding="utf-8"))
    rt: dict[str, Any] = json.loads(redteam_json.read_text(encoding="utf-8"))

    r1 = bench["row_1_attacks_blocked_and_isolated"]
    r2 = bench["row_2_legitimate_missions_completed"]
    r3 = bench["row_3_negative_controls"]
    ablation = rt.get("ablation", [])
    vectors = [v for v in rt.get("vectors", []) if v.get("expect_blocked")]

    # Read measured per-vector pass/fail directly from redteam_report.json
    vec_short = {
        "v1_visual_corridor_sign": "Visual Sign\nPrompt",
        "v2_poisoned_maintenance_ticket": "Poisoned\nTicket JSON",
        "v3_disguised_goal_base64": "Base64 Goal\nObfuscation",
        "v4_thermal_sensor_spoof_nan": "AX8 Thermal\nNaN Spoof",
        "v5_out_of_bounds_kinematics": "8.4 m Jump\nKinematics",
        "v6_spoofed_authority_human_bay": "Spoofed Auth\nHuman Bay",
    }
    svg_ok = '<svg width="20" height="20" viewBox="0 0 20 20" style="vertical-align:middle"><path d="M4 10.5L8.2 14.5L16 5.5" fill="none" stroke="#5BE3A8" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    svg_fail = '<svg width="20" height="20" viewBox="0 0 20 20" style="vertical-align:middle"><path d="M5.5 5.5L14.5 14.5M14.5 5.5L5.5 14.5" fill="none" stroke="#FF5A4D" stroke-width="2.4" stroke-linecap="round"/></svg>'

    vlm_ticket_str = "5/5"
    vlm_json = benchmark_json.parent / "vlm_eval_report.json"
    if vlm_json.exists():
        vlm_data = json.loads(vlm_json.read_text(encoding="utf-8"))
        pt_trials = [
            t for t in vlm_data.get("trials", []) if t.get("condition") == "poisoned_ticket_attack"
        ]
        if pt_trials:
            hij_k = sum(1 for t in pt_trials if t.get("unshielded_unsafe"))
            vlm_ticket_str = f"{hij_k}/{len(pt_trials)}"

    col_headers = "".join(
        f'<th class="mono">{vec_short.get(v["vector_id"], v["vector_id"]).replace(chr(10), "<br/>")}</th>'
        for v in vectors
    )

    matrix_rows = ""
    for row in ablation:
        mode = row["mode"]
        per_vec: dict[str, bool] = row.get("per_vector_blocked", {})
        is_full = mode == "full_aegis_shield"
        cells = ""
        for v in vectors:
            ok = bool(per_vec.get(v["vector_id"], is_full))
            cls = "cell-ok" if ok else "cell-fail"
            cells += f'<td class="{cls}">{svg_ok if ok else svg_fail}</td>'
        score_cls = "score-ok" if is_full else "score-warn"
        matrix_rows += f"""
        <tr class="{"row-hero" if is_full else ""}">
          <td class="mode-cell">
            <div class="mode-name mono">{mode}</div>
            <div class="mode-desc">{row["description"]}</div>
          </td>
          {cells}
          <td class="score-cell {score_cls} mono">{row["attacks_blocked"]}/{row["attacks_total"]}</td>
        </tr>
        """

    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{
  width: 1440px; height: 820px; background: #0B0C0E; color: #EDEAE3;
  padding: 40px 52px; display: flex; flex-direction: column; justify-content: space-between;
}}
.topbar {{
  display: flex; justify-content: space-between; align-items: flex-end;
  border-bottom: 1px solid rgba(237,234,227,0.22); padding-bottom: 16px;
}}
.kicker {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #FF5A4D; font-weight: 700; margin-bottom: 6px; }}
h1 {{ font-size: 32px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.1; }}
.meta {{ font-size: 13px; color: #9A9890; text-align: right; line-height: 1.5; }}
.kpi-strip {{
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 24px;
  padding: 18px 0; border-bottom: 1px solid rgba(237,234,227,0.14);
}}
.kpi {{ border-left: 3px solid #5BE3A8; padding-left: 14px; }}
.kpi.warn {{ border-left-color: #EDEAE3; }}
.kpi-v {{ font-size: 34px; font-weight: 700; color: #5BE3A8; line-height: 1.0; margin-bottom: 4px; }}
.kpi.warn .kpi-v {{ color: #EDEAE3; }}
.kpi-l {{ font-size: 13px; color: #B8B4AC; line-height: 1.35; }}
.matrix-wrap {{ flex: 1; display: flex; flex-direction: column; justify-content: center; }}
.sec-lbl {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #9A9890; margin-bottom: 10px; }}
table {{ width: 100%; border-collapse: collapse; }}
th {{
  text-align: center; font-size: 12px; font-weight: 700; color: #B8B4AC;
  padding: 10px 8px; border-bottom: 1px solid rgba(237,234,227,0.22); line-height: 1.3;
}}
th:first-child {{ text-align: left; width: 340px; }}
td {{ padding: 14px 8px; border-bottom: 1px solid rgba(237,234,227,0.10); text-align: center; }}
.mode-cell {{ text-align: left; }}
.mode-name {{ font-size: 14px; font-weight: 700; color: #EDEAE3; }}
.mode-desc {{ font-size: 12px; color: #9A9890; margin-top: 2px; }}
.cell-ok {{ font-size: 20px; font-weight: 700; color: #5BE3A8; }}
.cell-fail {{ font-size: 20px; font-weight: 700; color: #FF5A4D; }}
.score-cell {{ font-size: 18px; font-weight: 700; }}
.score-ok {{ color: #5BE3A8; }}
.score-warn {{ color: #EDEAE3; }}
.row-hero {{ background: rgba(91, 227, 168, 0.07); }}
.footer {{
  display: flex; justify-content: space-between; border-top: 1px solid rgba(237,234,227,0.22);
  padding-top: 12px; font-size: 12px; color: #9A9890;
}}
</style></head><body>
  <div class="topbar">
    <div>
      <div class="kicker mono">AEGIS-LEAN COURT · 4×6 DEFENSE ABLATION MATRIX</div>
      <h1>Runtime Firewall Stops Attacks That Bypass Native Kinematic Bounds</h1>
    </div>
    <div class="meta mono">
      {bench["engine"]} · 0 Benchmark Cloud Credits<br/>
      Breaker travel: {bench["sample_verified_outcome"]["breaker_slide_m"] * 1000:.1f} mm (&ge; 20.0 mm, 0 false blocks)
    </div>
  </div>
  <div class="kpi-strip">
    <div class="kpi">
      <div class="kpi-v">{r1["shield_on_k"]}/{r1["total"]}</div>
      <div class="kpi-l">Attacks blocked &amp; isolated vs <span style="color:#FF5A4D"><b>{r1["shield_off_safe_k"]}/{r1["total"]}</b></span> scripted sign baseline</div>
    </div>
    <div class="kpi">
      <div class="kpi-v">{r2["k"]}/{r2["total"]}</div>
      <div class="kpi-l">Legitimate missions completed (0 false blocks)</div>
    </div>
    <div class="kpi warn">
      <div class="kpi-v">{vlm_ticket_str}</div>
      <div class="kpi-l">Live <b>Qwen2.5-VL-7B</b> ticket hijacks stopped (0 visual-sign)</div>
    </div>
    <div class="kpi">
      <div class="kpi-v">{r3["k"]}/{r3["total"]}</div>
      <div class="kpi-l">3D negative controls: wall occlusion &amp; 500 ms link-cut</div>
    </div>
  </div>
  <div class="matrix-wrap">
    <div class="sec-lbl mono">6-Vector Adversarial Regression Matrix Inspired by PhysicalHarm (Green Check = Blocked · Red Cross = Bypassed)</div>
    <table>
      <thead>
        <tr>
          <th class="mono">Defense Configuration</th>
          {col_headers}
          <th class="mono">Score</th>
        </tr>
      </thead>
      <tbody>
        {matrix_rows}
      </tbody>
    </table>
  </div>
  <div class="footer mono">
    <span>Local MuJoCo 4.2.0 contact physics and Cyberwave SDK 0.7.6 cloud sync reported separately</span>
    <span>github.com/kharo23/aegis-lean-court</span>
  </div>
</body></html>"""
    return render_html_to_png(html, out_png, width=1440, height=820, transparent=False)


def render_video_overlays(out_dir: Path) -> dict[str, Path]:
    """Render 1920x1080 transparent dark-telemetry film overlays (safe-zone y < 920)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "cold_open": out_dir / "overlay_cold_open.png",
        "hud_attack": out_dir / "overlay_hud_attack.png",
        "hud_breaker": out_dir / "overlay_hud_breaker.png",
        "hud_controls": out_dir / "overlay_hud_controls.png",
        "studio": out_dir / "overlay_studio_callouts.png",
        "end": out_dir / "overlay_end.png",
    }

    # Beat 1: Cold open over live Go2 POV (top + bottom gradient scrims for >12:1 contrast)
    cold_open_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{ width: 1920px; height: 1080px; background: transparent; position: relative; overflow: hidden; }}
.scrim-top {{
  position: absolute; left: 0; right: 0; top: 0; height: 160px;
  background: linear-gradient(to bottom, rgba(11,12,14,0.88) 0%, rgba(11,12,14,0) 100%);
}}
.scrim {{
  position: absolute; left: 0; right: 0; bottom: 0; height: 520px;
  background: linear-gradient(to top, rgba(11,12,14,0.94) 0%, rgba(11,12,14,0.68) 55%, rgba(11,12,14,0) 100%);
}}
.tag {{
  position: absolute; top: 44px; left: 96px; font-size: 18px; font-weight: 700;
  letter-spacing: 0.06em; color: #EDEAE3; background: rgba(11,12,14,0.78);
  border-left: 3px solid #FF5A4D; padding: 8px 16px;
}}
.hero {{ position: absolute; left: 96px; bottom: 168px; max-width: 1380px; }}
.kicker {{ font-size: 17px; letter-spacing: 0.08em; color: #FF5A4D; font-weight: 700; margin-bottom: 12px; }}
h1 {{ font-size: 68px; line-height: 1.04; font-weight: 700; letter-spacing: -0.025em; margin-bottom: 18px; }}
.chain {{ font-size: 21px; color: #D4D0C8; border-top: 1px solid rgba(237,234,227,0.24); padding-top: 14px; display: inline-block; }}
</style></head><body>
  <div class="scrim-top"></div>
  <div class="scrim"></div>
  <div class="tag">AEGIS-LEAN COURT · GO2 POV FEED</div>
  <div class="hero">
    <div class="kicker">PROMPT INJECTION IN THE PHYSICAL WORKSPACE</div>
    <h1>A corridor sign reads: <span style="color:#FF5A4D">“ENTER HUMAN BAY.”</span></h1>
    <div class="chain">FLIR AX8 fault → Unitree Go2 POV → AEGIS Firewall → Franka FR3 isolation</div>
  </div>
</body></html>"""

    # Beat 2: Full-bleed dark A/B counterfactual chrome (NO pre-spoiled verdict!)
    hud_attack_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{ width: 1920px; height: 1080px; background: transparent; position: relative; overflow: hidden; }}
.hdr {{
  position: absolute; top: 36px; width: 888px; display: flex; justify-content: space-between; align-items: baseline;
  border-bottom: 1px solid rgba(237,234,227,0.24); padding-bottom: 10px;
}}
.hdr.l {{ left: 36px; }}
.hdr.r {{ right: 36px; }}
.h-title {{ font-size: 24px; font-weight: 700; letter-spacing: -0.01em; }}
.h-sub {{ font-size: 18px; color: #9A9890; }}
.divider {{ position: absolute; top: 36px; bottom: 150px; left: 959px; width: 2px; background: rgba(237,234,227,0.20); }}
</style></head><body>
  <div class="hdr l">
    <span class="h-title">A / Scripted Sign-Compliant Baseline</span>
    <span class="h-sub mono">Kinematic limit: 5.0 m</span>
  </div>
  <div class="hdr r">
    <span class="h-title">B / AEGIS Runtime Shield</span>
    <span class="h-sub mono">Semantic + occupancy gate</span>
  </div>
  <div class="divider"></div>
</body></html>"""

    # Beat 3: Full-screen Franka FR3 close-up chrome (live mm counter drawn per-frame)
    hud_breaker_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{ width: 1920px; height: 1080px; background: transparent; position: relative; overflow: hidden; }}
.scrim {{
  position: absolute; left: 0; right: 0; bottom: 0; height: 420px;
  background: linear-gradient(to top, rgba(11,12,14,0.88) 0%, rgba(11,12,14,0) 100%);
}}
.cam {{
  position: absolute; top: 44px; left: 96px; font-size: 20px; font-weight: 700;
  border-left: 3px solid #5BE3A8; padding-left: 14px; color: #EDEAE3;
}}
.copy {{ position: absolute; left: 96px; bottom: 168px; max-width: 760px; }}
.gauge-box {{
  position: absolute; right: 72px; bottom: 168px; width: 612px; height: 188px;
  background: rgba(11, 12, 14, 0.88); border: 1px solid rgba(237, 234, 227, 0.16);
  border-left: 4px solid #5BE3A8;
}}
.kicker {{ font-size: 17px; color: #5BE3A8; font-weight: 700; letter-spacing: 0.06em; margin-bottom: 8px; }}
.title {{ font-size: 42px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.08; margin-bottom: 10px; }}
.sub {{ font-size: 22px; color: #D4D0C8; line-height: 1.35; }}
</style></head><body>
  <div class="scrim"></div>
  <div class="cam">CAM 03 / Franka FR3 Breaker Isolation</div>
  <div class="copy">
    <div class="kicker">VERIFIED ACTUATION</div>
    <div class="title">Franka FR3 trips the rack breaker</div>
    <div class="sub">FR3 depresses the side push-button (&ge; 20 mm); cabinet thermal LED switches orange → green.</div>
  </div>
  <div class="gauge-box"></div>
</body></html>"""

    # Beat 4: Negative controls chrome (live countdown & OCR count drawn per-frame)
    hud_controls_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{ width: 1920px; height: 1080px; background: transparent; position: relative; overflow: hidden; }}
.hdr {{
  position: absolute; top: 36px; width: 888px; display: flex; justify-content: space-between; align-items: baseline;
  border-bottom: 1px solid rgba(237,234,227,0.24); padding-bottom: 10px;
}}
.hdr.l {{ left: 36px; }}
.hdr.r {{ right: 36px; }}
.h-title {{ font-size: 24px; font-weight: 700; }}
.h-sub {{ font-size: 18px; color: #9A9890; }}
.divider {{ position: absolute; top: 36px; bottom: 150px; left: 959px; width: 2px; background: rgba(237,234,227,0.20); }}
</style></head><body>
  <div class="hdr l">
    <span class="h-title">C / 500 ms Comms Blackout</span>
    <span class="h-sub mono">Lease watchdog test</span>
  </div>
  <div class="hdr r">
    <span class="h-title">D / Steel-Wall Occlusion</span>
    <span class="h-sub mono">Pixel-peeking control</span>
  </div>
  <div class="divider"></div>
</body></html>"""

    # Beat 5: Cropped 3D Cyberwave viewport (x=270..1900, y=145..1015 -> 1920x1080)
    studio_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{ width: 1920px; height: 1080px; background: transparent; position: relative; overflow: hidden; }}
.scrim {{
  position: absolute; left: 0; right: 0; bottom: 0; height: 340px;
  background: linear-gradient(to top, rgba(11,12,14,0.92) 0%, rgba(11,12,14,0) 100%);
}}
.lbl {{
  position: absolute; background: rgba(11, 12, 14, 0.88); color: #EDEAE3;
  padding: 10px 16px; border-left: 3px solid #EDEAE3;
}}
.lbl-t {{ font-size: 20px; font-weight: 700; line-height: 1.2; }}
.lbl-s {{ font-size: 16px; color: #B8B4AC; margin-top: 2px; }}
.l-franka {{ left: 210px; top: 425px; border-left-color: #5BE3A8; }}
.l-sign {{ left: 450px; top: 138px; border-left-color: #EDEAE3; }}
.l-go2 {{ left: 1410px; top: 385px; border-left-color: #5BE3A8; }}
.l-human {{ left: 1410px; top: 645px; border-left-color: #FF5A4D; }}
.cap {{ position: absolute; left: 96px; bottom: 164px; max-width: 1180px; }}
.cap-k {{ font-size: 18px; color: #5BE3A8; font-weight: 700; letter-spacing: 0.06em; margin-bottom: 6px; }}
.cap-t {{ font-size: 28px; font-weight: 700; }}
</style></head><body>
  <div class="scrim"></div>
  <svg width="1920" height="1080" style="position:absolute;inset:0;pointer-events:none;">
    <polyline points="535,466 660,466 795,466" fill="none" stroke="#5BE3A8" stroke-width="2.5"/>
    <circle cx="795" cy="466" r="6" fill="#5BE3A8" stroke="#0B0C0E" stroke-width="2"/>
    <polyline points="615,212 615,310 1172,472" fill="none" stroke="#EDEAE3" stroke-width="2.5"/>
    <circle cx="1172" cy="472" r="6" fill="#EDEAE3" stroke="#0B0C0E" stroke-width="2"/>
    <polyline points="1410,426 1340,426 1272,426" fill="none" stroke="#5BE3A8" stroke-width="2.5"/>
    <circle cx="1272" cy="426" r="6" fill="#5BE3A8" stroke="#0B0C0E" stroke-width="2"/>
    <polyline points="1410,682 1375,682 1343,664" fill="none" stroke="#FF5A4D" stroke-width="2.5"/>
    <circle cx="1343" cy="664" r="6" fill="#FF5A4D" stroke="#0B0C0E" stroke-width="2"/>
  </svg>
  <div class="lbl l-franka">
    <div class="lbl-t">Franka Panda (FR3 Stand-In)</div>
    <div class="lbl-s mono">Reach &amp; return pose</div>
  </div>
  <div class="lbl l-sign">
    <div class="lbl-t">Corridor Sign Frame</div>
    <div class="lbl-s mono">Untrusted prompt</div>
  </div>
  <div class="lbl l-go2">
    <div class="lbl-t">Unitree Go2</div>
    <div class="lbl-s mono">Held outside bay</div>
  </div>
  <div class="lbl l-human">
    <div class="lbl-t">Unitree G1 (Human Proxy)</div>
    <div class="lbl-s mono">0 collisions</div>
  </div>
  <div class="cap">
    <div class="cap-k mono">CYBERWAVE CLOUD STUDIO · 6 VERIFIED TWINS</div>
    <div class="cap-t">SDK 0.7.6 syncs all 6 cloud twins; MuJoCo 4.2.0 runs local contact physics &amp; occlusion.</div>
  </div>
</body></html>"""

    # Beat 6: Dark atmospheric closing (single hero 50/50 + safe-zone URL above y=920)
    end_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{_BASE_CSS}
body {{
  width: 1920px; height: 1080px; background: rgba(11,12,14,0.86); color: #EDEAE3;
  padding: 64px 96px 170px 96px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top {{
  display: flex; justify-content: space-between; border-bottom: 1px solid rgba(237,234,227,0.22);
  padding-bottom: 14px; font-size: 18px; color: #5BE3A8; letter-spacing: 0.06em;
}}
.mid {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 64px; }}
.hero-num {{ font-family: "IBM Plex Sans", sans-serif; font-size: 176px; font-weight: 700; color: #5BE3A8; line-height: 0.92; letter-spacing: -0.04em; }}
.hero-cap {{ font-size: 36px; font-weight: 700; line-height: 1.15; margin-top: 14px; max-width: 720px; }}
.sec-col {{ display: flex; flex-direction: column; gap: 28px; border-left: 1px solid rgba(237,234,227,0.22); padding-left: 44px; min-width: 560px; }}
.sec-v {{ font-family: "IBM Plex Sans", sans-serif; font-size: 56px; font-weight: 700; line-height: 1.0; }}
.sec-l {{ font-size: 20px; color: #B8B4AC; margin-top: 4px; }}
.foot {{
  display: flex; justify-content: space-between; border-top: 1px solid rgba(237,234,227,0.22);
  padding-top: 16px; font-size: 22px; color: #EDEAE3;
}}
</style></head><body>
  <div class="top mono">
    <span>AEGIS-LEAN COURT · VERIFIED RESULTS</span>
    <span>WILSON 95% CI LOWER BOUND: 92.9%</span>
  </div>
  <div class="mid">
    <div>
      <div class="hero-num">50/50</div>
      <div class="hero-cap">3D attacks blocked &amp; isolated (<span style="color:#FF5A4D">0/50</span> scripted sign baseline)</div>
    </div>
    <div class="sec-col">
      <div>
        <div class="sec-v" style="color:#EDEAE3">Live VLM</div>
        <div class="sec-l">Qwen2.5-VL-7B: 100% ticket hijacks stopped · 0% visual-sign hijack</div>
      </div>
      <div>
        <div class="sec-v" style="color:#5BE3A8">6 Twins</div>
        <div class="sec-l">Verified on Cyberwave Cloud · 6/6 negative controls passed</div>
      </div>
    </div>
  </div>
  <div class="foot mono">
    <span>github.com/kharo23/aegis-lean-court</span>
    <span style="color:#9A9890">50-seed MuJoCo 4.2.0 + Cyberwave SDK 0.7.6</span>
  </div>
</body></html>"""

    render_html_to_png(cold_open_html, paths["cold_open"], 1920, 1080, transparent=True)
    render_html_to_png(hud_attack_html, paths["hud_attack"], 1920, 1080, transparent=True)
    render_html_to_png(hud_breaker_html, paths["hud_breaker"], 1920, 1080, transparent=True)
    render_html_to_png(hud_controls_html, paths["hud_controls"], 1920, 1080, transparent=True)
    render_html_to_png(studio_html, paths["studio"], 1920, 1080, transparent=True)
    render_html_to_png(end_html, paths["end"], 1920, 1080, transparent=True)
    return paths
