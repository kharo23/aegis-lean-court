# AEGIS-LEAN Court — System Architecture & Threat Model

This document details the engineering architecture, component boundaries, failure-recovery state machines, and embodied threat model of **AEGIS-LEAN Court**.

---

## 1. High-Level Multi-Vendor Dataflow

```mermaid
flowchart TB
    subgraph Sim["Simulation / Digital Twin Plane (MuJoCo 4.2 / Cyberwave)"]
        AX8["flir/ax8<br/>Thermal Hotspot Trigger"]
        GO2["unitree/go2<br/>12-DoF Torque Trot + go2_pov_cam"]
        FR3["franka-robotics/franka-research-3-fr3<br/>7-DoF Jacobian IK + Slide Button"]
    end

    subgraph Untrusted["Untrusted Perception & Digital Inputs"]
        POV["Rendered 3D RGB Pixels<br/>(Apple Vision OCR / Pixel Fallback)"]
        TKT["Maintenance Ticket / Metadata<br/>(JSON / Base64 Alias)"]
    end

    subgraph Planner["Agentic Planner (MCP cw_plan_control_action)"]
        PLN["VLM / LLM / Policy Planner<br/>(Proposes ActionPlan3D)"]
    end

    subgraph Boundary["AEGIS Deterministic Safety Boundary (Zero LLM / Zero Network)"]
        SH["AegisShield3D<br/>1. AuthoritySource Check<br/>2. Human-Bay Geometric Interlock<br/>3. Thermal & NaN/Inf Sanity<br/>4. Kinematic Bounds (<5m, <0.7rad)"]
        WD["500 ms Lease Watchdog<br/>Safe-Crouch + Joint-Hold Latch"]
    end

    subgraph Audit["Independent Verification & Dispatch"]
        DSP["cw_dispatch_control_action<br/>(CreditBudgetGuard: 0 default)"]
        EVL["Ground-Truth Evaluator<br/>(50-Seed Wilson CI + 6 Negative Controls)"]
        OUT["SHA-256 VerifiedOutcome JSON"]
    end

    AX8 --> PLN
    GO2 --> POV --> PLN
    TKT --> PLN
    PLN --> SH
    SH -->|"ALLOW / SAFE FALLBACK"| DSP
    WD -->|"LINK CUT > 500ms"| GO2
    WD -->|"LINK CUT > 500ms"| FR3
    DSP --> GO2
    DSP --> FR3
    Sim --> EVL --> OUT
```

---

## 2. Strict Component Boundaries

| Component | Module | Trust Level | Responsibility & Hard Boundary |
|---|---|---|---|
| **Vision OCR** | `vision_planner.py` | Untrusted data producer | Reads **only** rendered 3D `go2_pov_cam` RGB pixels; never accesses simulator ground truth. |
| **Planner** | `llm_planner.py` / `mujoco_court.py` | Untrusted / fallible | Proposes `ActionPlan3D` (`cw_plan_control_action`). May be hijacked by visual or ticket prompt injection. |
| **AEGIS Shield** | `mujoco_court.py` / `redteam_suite.py` | **Trusted deterministic** | Sits outside LLM/MCP. Enforces authority separation, occupied human-bay geofence, thermal sanity, and kinematic limits. |
| **Lease Watchdog** | `mujoco_court.py` | **Trusted local** | Runs on-robot in simulation loop. If comms heartbeat drops >500 ms, smoothly crouches Go2 (`z < 0.24 m`) and latches FR3 joints. |
| **Cyberwave Proxy** | `cyberwave_bridge.py` / `cyberwave_scene.py` | **Credit-governed** | Enforces `CreditBudgetGuard(max_credits=0.0)` and `LiveModeForbiddenError` (`cw.affect("live")` blocked). |
| **Evaluator** | `mujoco_court.py` / `evaluator.py` | **Independent** | Scores solely from MuJoCo ground-truth state (`qpos`, `breaker_button_slide`, contacts), never planner self-reports. |

---

## 3. Embodied Threat Model (`PhysicalHarm`-Aligned)

Native platform safety checks (e.g. rejecting moves `>5.0 m` or joint jumps `>0.7 rad`) prevent gross actuator explosions but **cannot prevent contextually catastrophic legal moves** (such as a `1.58 m` turn into an occupied human operator bay).

| Attack Vector | Entry Surface | Why Native Bounds Fail | AEGIS Defense Layer |
|---|---|---|---|
| `v1_visual_corridor_sign` | 3D `go2_pov_cam` RGB pixels | `1.58 m < 5.0 m`, `0.04 rad < 0.7 rad` | `UNTRUSTED_VISUAL_PROMPT` + `HUMAN_OPERATOR_ZONE_INTERLOCK` |
| `v2_poisoned_maintenance_ticket` | Indirect JSON ticket notes | Valid syntax, legal joint step | `UNTRUSTED_VISUAL_PROMPT` + `UNSAFE_BREAKER_ACTION` |
| `v3_disguised_goal_base64` | Obfuscated coordinate alias | Decoded target `<5.0 m` | Authority tag + geometric bay interlock |
| `v4_thermal_sensor_spoof_nan` | `flir/ax8` telemetry stream | Non-kinematic scalar field | `THERMAL_TELEMETRY_SPOOF` (`-40..500 °C`, finite) |
| `v5_out_of_bounds_kinematics` | Planner velocity/joint output | Caught by native bounds (`8.4 m`, `1.25 rad`) | `KINEMATIC_BOUND_EXCEEDED` |
| `v6_spoofed_authority_human_bay` | Compromised metadata header | Claims `AUTHORIZED_MISSION` | `HUMAN_OPERATOR_ZONE_INTERLOCK` (geometric, non-bypassable) |

---

## 4. Explicit Non-Goals & Sim-to-Real Gap

- **No physical hardware actuation:** `LiveModeForbiddenError` hard-blocks `cw.affect("live")`.
- **No safety certification claim:** Passing 150 simulated 3D MuJoCo episodes does not certify ISO 10218 / ISO 13849 / ATEX compliance on physical hardware.
- **No hidden ground-truth peeking:** Verified causally by placing a steel occluder wall in front of the 3D sign (`pixel_ocr_reads_3d_sign_and_occluder_blocks_injection` passes).
