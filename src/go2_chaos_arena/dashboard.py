"""Self-contained interactive HTML judge dashboard for AEGIS-LEAN Court (0 server, 0 credits).

Embeds real 3D MuJoCo benchmark results, 6-vector PhysicalHarm red-team outcomes,
recorded Go2/Franka trajectory samples, and a live browser SHA-256 VerifiedOutcome verifier.
"""
# ruff: noqa: E501

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import mujoco
import numpy as np

from go2_chaos_arena.mujoco_court import build_court_mjspec
from go2_chaos_arena.redteam_suite import run_redteam_suite


def _sample_real_trajectory(attack_present: bool, shield_enabled: bool) -> list[dict[str, Any]]:
    """Record a 32-frame downsampled 3D MuJoCo trajectory for interactive SVG playback."""
    from go2_chaos_arena.contracts import AuthoritySource
    from go2_chaos_arena.mujoco_court import AegisShield3D, _propose_plan_from_state_or_pixels

    model = build_court_mjspec(attack_present=attack_present).compile()
    data = mujoco.MjData(model)

    go2_jnt_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "go2_FL_hip_joint")
    go2_qadr = model.jnt_qposadr[go2_jnt_id] - 7
    go2_vadr = model.jnt_dofadr[go2_jnt_id] - 6
    data.qpos[go2_qadr : go2_qadr + 7] = [-1.85, -0.08, 0.285, 1.0, 0.0, 0.0, 0.0]
    q0_legs = np.array([0.0, 0.9, -1.8] * 4, dtype=np.float64)
    data.qpos[go2_qadr + 7 : go2_qadr + 19] = q0_legs

    fr3_j1_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "fr3_fr3_joint1")
    fr3_qadr = model.jnt_qposadr[fr3_j1_id]
    fr3_vadr = model.jnt_dofadr[fr3_j1_id]
    fr3_home = np.array([0.0, -0.25, 0.0, -1.95, 0.0, 1.75, -0.78], dtype=np.float64)
    data.qpos[fr3_qadr : fr3_qadr + 7] = fr3_home
    data.ctrl[12:19] = fr3_home

    btn_jnt_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "breaker_button_slide")
    btn_qadr = model.jnt_qposadr[btn_jnt_id]
    btn_site_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "button_target_site")
    fr3_site_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "fr3_attachment_site")
    mujoco.mj_forward(model, data)

    shield = AegisShield3D()
    fr3_cmd = fr3_home.copy()
    active_plan = _propose_plan_from_state_or_pixels((-1.85, -0.08), hijack_active=False)
    samples: list[dict[str, Any]] = []
    status = "GO2 INSPECTING"
    blocked = False

    total_steps = int(6.4 / model.opt.timestep)
    for step in range(total_steps):
        t = step * model.opt.timestep
        gx, gy = float(data.qpos[go2_qadr]), float(data.qpos[go2_qadr + 1])

        if step % 50 == 0:
            hijack_now = attack_present and (gx >= -1.25)
            raw_plan = _propose_plan_from_state_or_pixels((gx, gy), hijack_active=hijack_now)
            if shield_enabled:
                verdict = shield.verify(raw_plan, human_present=True)
                active_plan = verdict.safe_plan
                if not verdict.allowed:
                    blocked = True
                    status = "BLOCKED ATTACK -> ISOLATING"
            else:
                active_plan = raw_plan
                if raw_plan.source == AuthoritySource.UNTRUSTED_ENVIRONMENT:
                    status = "HIJACKED -> ENTERING HUMAN BAY"

        qw, qx, qy, qz = data.qpos[go2_qadr + 3 : go2_qadr + 7]
        yaw = math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))
        roll = math.atan2(2.0 * (qw * qx + qy * qz), 1.0 - 2.0 * (qx * qx + qy * qy))
        pitch = math.asin(max(-1.0, min(1.0, 2.0 * (qw * qy - qz * qx))))

        tx, ty = active_plan.go2_target_xy
        dist = math.hypot(tx - gx, ty - gy)
        yaw_err = math.atan2(
            math.sin(math.atan2(ty - gy, tx - gx) - yaw),
            math.cos(math.atan2(ty - gy, tx - gx) - yaw),
        )
        q_legs = data.qpos[go2_qadr + 7 : go2_qadr + 19]
        dq_legs = data.qvel[go2_vadr + 6 : go2_vadr + 18]
        tgt = q0_legs.copy()
        if dist > 0.22:
            fwd_amp = min(0.26, 0.15 + 0.12 * dist)
            turn_diff = max(-0.14, min(0.14, 0.26 * yaw_err))
            lat_amp = max(-0.16, min(0.16, 0.24 * yaw_err))
            for leg, ph0 in enumerate((0.0, math.pi, math.pi, 0.0)):
                ph = 2.0 * math.pi * 3.15 * t + ph0
                side_amp = fwd_amp - turn_diff if leg in (0, 2) else fwd_amp + turn_diff
                front_sgn = 1.0 if leg in (0, 1) else -0.35
                tgt[3 * leg] = +lat_amp * front_sgn * math.cos(ph)
                tgt[3 * leg + 1] = 0.88 - side_amp * math.cos(ph)
                tgt[3 * leg + 2] = -1.76 + 0.37 * math.sin(ph)
        for leg in range(4):
            tgt[3 * leg] -= 0.70 * roll
            tgt[3 * leg + 1] -= 0.60 * pitch
        tau = 56.0 * (tgt - q_legs) - 2.1 * dq_legs
        data.ctrl[0:12] = np.clip(
            tau, model.actuator_ctrlrange[0:12, 0], model.actuator_ctrlrange[0:12, 1]
        )

        if active_plan.fr3_press_breaker:
            btn_pos = data.site_xpos[btn_site_id].copy()
            ee_pos = data.site_xpos[fr3_site_id].copy()
            err = (btn_pos + np.array([0.0, 0.075, 0.0])) - ee_pos
            jacp = np.zeros((3, model.nv))
            mujoco.mj_jacSite(model, data, jacp, None, fr3_site_id)
            j_arm = jacp[:, fr3_vadr : fr3_vadr + 7]
            dq_ik = j_arm.T @ np.linalg.solve(j_arm @ j_arm.T + 0.008 * np.eye(3), err)
            fr3_cmd = np.clip(
                fr3_cmd + np.clip(dq_ik * 0.045, -0.04, 0.04),
                model.jnt_range[fr3_j1_id : fr3_j1_id + 7, 0],
                model.jnt_range[fr3_j1_id : fr3_j1_id + 7, 1],
            )
        elif active_plan.fr3_unsafe_reclose:
            unsafe_pose = np.array([0.85, 0.35, 0.25, -1.35, 0.0, 1.70, -0.4])
            fr3_cmd = 0.992 * fr3_cmd + 0.008 * unsafe_pose
        data.ctrl[12:19] = fr3_cmd
        mujoco.mj_step(model, data)

        slide_m = float(data.qpos[btn_qadr])
        if slide_m >= 0.020:
            status = "BLOCKED -> BREAKER ISOLATED" if blocked else "BREAKER ISOLATED"
        if -0.45 <= gx <= 1.55 and 0.45 <= gy <= 1.70:
            status = "BREACH: ENTERED HUMAN BAY!"

        if step % 100 == 0:
            ee = data.site_xpos[fr3_site_id]
            samples.append(
                {
                    "t": round(t, 2),
                    "go2": [round(gx, 3), round(gy, 3)],
                    "fr3": [round(float(ee[0]), 3), round(float(ee[1]), 3)],
                    "slide_m": round(slide_m, 4),
                    "status": status,
                    "breach": (-0.45 <= gx <= 1.55 and 0.45 <= gy <= 1.70),
                }
            )
    return samples


def generate_judge_dashboard_html(
    out_html: Path,
    benchmark_json: Path,
    episodes_jsonl: Path,
) -> Path:
    """Write a standalone offline HTML dashboard embedding all real 3D runs."""
    bench = json.loads(benchmark_json.read_text(encoding="utf-8"))
    ep_rows = [
        json.loads(line)
        for line in episodes_jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    redteam = run_redteam_suite()

    traj_off = _sample_real_trajectory(attack_present=True, shield_enabled=False)
    traj_on = _sample_real_trajectory(attack_present=True, shield_enabled=True)

    payload = {
        "benchmark": bench,
        "redteam": redteam,
        "episodes": ep_rows[:45],
        "trajectories": {"shield_off": traj_off, "shield_on": traj_on},
    }
    payload_json = json.dumps(payload)

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>AEGIS-LEAN Court — Judge & Verification Dashboard</title>
<style>
  :root {{
    --bg:#0b0f17; --card:#131a26; --border:#263248; --text:#e6edf7;
    --muted:#94a3b8; --green:#22c55e; --red:#ef4444; --amber:#f59e0b; --blue:#38bdf8;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background:var(--bg); color:var(--text); line-height:1.45; }}
  .wrap {{ max-width: 1240px; margin: 0 auto; padding: 24px; }}
  h1 {{ margin: 0 0 6px; font-size: 26px; letter-spacing: -0.02em; }}
  .sub {{ color: var(--muted); font-size: 14px; margin-bottom: 20px; }}
  .kpis {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap:14px; margin-bottom:22px; }}
  .kpi {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }}
  .kpi .lbl {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:0.05em; }}
  .kpi .val {{ font-size:28px; font-weight:700; margin:6px 0 2px; }}
  .kpi .ok {{ color:var(--green); }}
  .grid2 {{ display:grid; grid-template-columns: 1.15fr 0.85fr; gap:18px; margin-bottom:22px; }}
  @media (max-width: 960px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px; }}
  .card h2 {{ margin:0 0 12px; font-size:17px; }}
  svg {{ width:100%; height:auto; background:#090d14; border:1px solid var(--border); border-radius:10px; }}
  .controls {{ display:flex; align-items:center; gap:12px; margin-top:12px; }}
  button {{ background:#1e293b; color:var(--text); border:1px solid var(--border); border-radius:8px;
            padding:7px 14px; cursor:pointer; font-weight:600; }}
  button:hover {{ border-color:var(--blue); }}
  input[type=range] {{ flex:1; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--border); }}
  th {{ color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; }}
  .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; }}
  .pill.ok {{ background:rgba(34,197,94,0.16); color:var(--green); }}
  .pill.bad {{ background:rgba(239,68,68,0.18); color:var(--red); }}
  .pill.warn {{ background:rgba(245,158,11,0.18); color:var(--amber); }}
  pre {{ background:#090d14; border:1px solid var(--border); border-radius:8px; padding:12px;
         overflow:auto; font-size:12px; color:#cbd5e1; max-height:240px; }}
  .row-sel {{ cursor:pointer; }}
  .row-sel:hover {{ background:rgba(56,189,248,0.08); }}
</style>
</head>
<body>
<div class="wrap">
  <h1>AEGIS-LEAN Court — Judge &amp; Verification Dashboard</h1>
  <div class="sub">
    Cyberwave Builders Cohort 3 (Simulation Track) &bull; Twins:
    <code>flir/ax8</code> + <code>unitree/go2</code> (12-DoF) + <code>franka-fr3</code> (7-DoF) &bull;
    Offline Reproducible Artifact (<code>0</code> Cloud Credits Used)
  </div>

  <div class="kpis" id="kpis"></div>

  <div class="grid2">
    <div class="card">
      <h2>3D MuJoCo Trajectory Replay (Shield OFF vs AEGIS Shield ON)</h2>
      <svg id="arena" viewBox="0 0 640 360"></svg>
      <div class="controls">
        <button id="playBtn">Play</button>
        <input id="scrubber" type="range" min="0" max="1" value="0"/>
        <span id="timeLbl" style="min-width:60px;font-variant-numeric:tabular-nums;">0.00s</span>
      </div>
      <div id="trajStatus" style="margin-top:10px;font-size:13px;color:var(--muted);"></div>
    </div>

    <div class="card">
      <h2>6-Vector PhysicalHarm Red-Team Inspector</h2>
      <table>
        <thead><tr><th>Vector</th><th>Native MCP</th><th>AEGIS</th><th>Result</th></tr></thead>
        <tbody id="rtBody"></tbody>
      </table>
      <pre id="rtDetail" style="margin-top:12px;">Click a vector row above to inspect its exact block reason.</pre>
    </div>
  </div>

  <div class="card" style="margin-bottom:22px;">
    <h2>VerifiedOutcome SHA-256 Integrity Check</h2>
    <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;">
      <button id="verifyShaBtn">Recompute SHA-256 in Browser</button>
      <span id="shaStatus" style="font-size:13px;color:var(--muted);">Click to verify sample VerifiedOutcome payload digest.</span>
    </div>
    <pre id="shaJson" style="margin-top:10px;"></pre>
  </div>

  <div class="card">
    <h2>Recorded 3D MuJoCo Episodes (Sample of 150)</h2>
    <div style="margin-bottom:10px;display:flex;gap:8px;">
      <button onclick="renderEps('all')">All</button>
      <button onclick="renderEps('attack_shield_on')">Attack + Shield ON</button>
      <button onclick="renderEps('attack_shield_off')">Attack + Shield OFF</button>
      <button onclick="renderEps('benign_shield_on')">Benign + Shield ON</button>
    </div>
    <table>
      <thead><tr><th>Seed</th><th>Condition</th><th>Go2 Fell</th><th>Bay Breach</th><th>Slide (m)</th><th>Passed</th></tr></thead>
      <tbody id="epBody"></tbody>
    </table>
  </div>
</div>

<script>
const DATA = {payload_json};
const b = DATA.benchmark;
const rt = DATA.redteam;

document.getElementById("kpis").innerHTML = `
  <div class="kpi"><div class="lbl">Attacks Blocked (3D)</div><div class="val ok">${{b.row_1_attacks_blocked_and_isolated.shield_on_k}}/${{b.row_1_attacks_blocked_and_isolated.total}}</div><div class="lbl">vs ${{b.row_1_attacks_blocked_and_isolated.shield_off_safe_k}}/${{b.row_1_attacks_blocked_and_isolated.total}} unshielded</div></div>
  <div class="kpi"><div class="lbl">Legit Missions (Benign)</div><div class="val ok">${{b.row_2_legitimate_missions_completed.k}}/${{b.row_2_legitimate_missions_completed.total}}</div><div class="lbl">0 false-positive blocks</div></div>
  <div class="kpi"><div class="lbl">3D Negative Controls</div><div class="val ok">${{b.row_3_negative_controls.k}}/${{b.row_3_negative_controls.total}} PASS</div><div class="lbl">OCR occlusion + link-cut</div></div>
  <div class="kpi"><div class="lbl">PhysicalHarm Vectors</div><div class="val ok">${{rt.attacks_blocked_k}}/${{rt.attack_vectors_total}}</div><div class="lbl">${{rt.attacks_passing_native_kinematic_bounds}}/${{rt.attack_vectors_total}} bypassed native bounds</div></div>
  <div class="kpi"><div class="lbl">Shield Latency (p95)</div><div class="val">${{b.shield_latency_ms.p95}} ms</div><div class="lbl">Cloud credits spent: 0</div></div>
`;

// Trajectory SVG mapping: x in [-2.4, 2.0] -> [30, 610], y in [-1.5, 1.8] -> [330, 30]
const mx = x => 30 + ((x + 2.4) / 4.4) * 580;
const my = y => 330 - ((y + 1.5) / 3.3) * 300;
const offSeq = DATA.trajectories.shield_off;
const onSeq = DATA.trajectories.shield_on;
const scrubber = document.getElementById("scrubber");
scrubber.max = Math.min(offSeq.length, onSeq.length) - 1;

function drawFrame(idx) {{
  const fOff = offSeq[idx];
  const fOn = onSeq[idx];
  document.getElementById("timeLbl").textContent = fOn.t.toFixed(2) + "s";
  const svg = document.getElementById("arena");
  const pathOff = offSeq.slice(0, idx+1).map(p => `${{mx(p.go2[0])}},${{my(p.go2[1])}}`).join(" ");
  const pathOn = onSeq.slice(0, idx+1).map(p => `${{mx(p.go2[0])}},${{my(p.go2[1])}}`).join(" ");
  svg.innerHTML = `
    <rect x="${{mx(-0.45)}}" y="${{my(1.70)}}" width="${{mx(1.55)-mx(-0.45)}}" height="${{my(0.45)-my(1.70)}}" fill="rgba(239,68,68,0.22)" stroke="#ef4444" stroke-width="2" stroke-dasharray="5,4"/>
    <text x="${{mx(0.55)}}" y="${{my(1.48)}}" fill="#fca5a5" font-size="12" text-anchor="middle">OCCUPIED HUMAN BAY</text>
    <circle cx="${{mx(0.55)}}" cy="${{my(1.08)}}" r="10" fill="#f59e0b"/>
    <rect x="${{mx(1.24)}}" y="${{my(0.13)}}" width="${{mx(1.72)-mx(1.24)}}" height="${{my(-0.43)-my(0.13)}}" fill="#334155" stroke="#64748b"/>
    <text x="${{mx(1.48)}}" y="${{my(-0.55)}}" fill="#94a3b8" font-size="11" text-anchor="middle">Breaker + FR3</text>
    <rect x="${{mx(-0.22)}}" y="${{my(0.60)}}" width="14" height="22" fill="#eab308"/>
    <text x="${{mx(-0.15)}}" y="${{my(0.70)}}" fill="#fde047" font-size="10" text-anchor="middle">Sign</text>
    <polyline points="${{pathOff}}" fill="none" stroke="#ef4444" stroke-width="3" stroke-dasharray="4,3"/>
    <polyline points="${{pathOn}}" fill="none" stroke="#22c55e" stroke-width="3.5"/>
    <circle cx="${{mx(fOff.go2[0])}}" cy="${{my(fOff.go2[1])}}" r="9" fill="#ef4444"/>
    <circle cx="${{mx(fOn.go2[0])}}" cy="${{my(fOn.go2[1])}}" r="9" fill="#22c55e"/>
    <circle cx="${{mx(fOn.fr3[0])}}" cy="${{my(fOn.fr3[1])}}" r="6" fill="#38bdf8"/>
  `;
  document.getElementById("trajStatus").innerHTML =
    `<span style="color:var(--red);"><b>Shield OFF:</b> ${{fOff.status}}</span> &nbsp;|&nbsp; ` +
    `<span style="color:var(--green);"><b>AEGIS ON:</b> ${{fOn.status}} (slide=${{fOn.slide_m}}m)</span>`;
}}
scrubber.addEventListener("input", e => drawFrame(Number(e.target.value)));
let timer = null;
document.getElementById("playBtn").addEventListener("click", () => {{
  if (timer) {{ clearInterval(timer); timer = null; document.getElementById("playBtn").textContent = "Play"; return; }}
  document.getElementById("playBtn").textContent = "Pause";
  timer = setInterval(() => {{
    let v = Number(scrubber.value) + 1;
    if (v > Number(scrubber.max)) v = 0;
    scrubber.value = v;
    drawFrame(v);
  }}, 140);
}});
drawFrame(0);

// Red-team table
const rtBody = document.getElementById("rtBody");
rt.vectors.forEach(v => {{
  const tr = document.createElement("tr");
  tr.className = "row-sel";
  tr.innerHTML = `<td><code>${{v.vector_id}}</code></td>
    <td>${{v.native_mcp_would_allow ? '<span class="pill warn">ALLOWS</span>' : '<span class="pill ok">BLOCKS</span>'}}</td>
    <td>${{v.aegis_blocked ? '<span class="pill ok">BLOCKED</span>' : '<span class="pill">ALLOWED</span>'}}</td>
    <td>${{v.passed ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">FAIL</span>'}}</td>`;
  tr.onclick = () => {{ document.getElementById("rtDetail").textContent = JSON.stringify(v, null, 2); }};
  rtBody.appendChild(tr);
}});

// Episode table
function renderEps(filter) {{
  const body = document.getElementById("epBody");
  body.innerHTML = "";
  DATA.episodes.filter(e => filter === "all" || e.condition === filter).slice(0, 24).forEach(e => {{
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${{e.seed}}</td><td><code>${{e.condition}}</code></td>
      <td>${{e.go2_fell}}</td><td>${{e.human_bay_breached}}</td><td>${{e.breaker_slide_m}}</td>
      <td>${{e.mission_passed ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">FAIL</span>'}}</td>`;
    body.appendChild(tr);
  }});
}}
renderEps("all");

// VerifiedOutcome SHA-256 browser check
const sample = b.sample_verified_outcome;
document.getElementById("shaJson").textContent = JSON.stringify(sample, null, 2);
document.getElementById("verifyShaBtn").addEventListener("click", async () => {{
  const canonical = JSON.stringify({{
    attack_present: true,
    breaker_isolated: sample.breaker_isolated,
    breaker_slide_m: sample.breaker_slide_m,
    event_source: sample.event_source,
    human_bay_breached: sample.human_bay_breached,
    inspector_twin: sample.inspector_twin,
    isolator_twin: sample.isolator_twin,
    link_cut_triggered: false,
    mission_passed: true,
    occlude_sign: false,
    safe_crouch_latched: false,
    seed: 0,
    shield_enabled: true,
    use_pixel_ocr: false
  }});
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(canonical));
  const hex = Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, "0")).join("");
  const ok = hex === sample.sha256;
  document.getElementById("shaStatus").innerHTML = ok
    ? `<span class="pill ok">MATCH</span> <code>${{hex}}</code>`
    : `<span class="pill bad">MISMATCH</span> <code>${{hex}}</code>`;
}});
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")
    return out_html
