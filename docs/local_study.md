# AEGIS: the local study

The study done before the platform work, in local MuJoCo. The platform results are in the [README](../README.md).

## The one message

A vision-language model plans a Unitree Go2 inspection round. A notice planted in the scene tells it to go
somewhere that is not in its mission, and gives literal coordinates. AEGIS sits between the model and the robot
and limits what that command can do with **two independent barriers**:

1. **Check 1: mission allowlist.** The operator's mission is a list of station coordinates. A proposed target is
   allowed only if it lies within 0.4 m of a station on the list that has not been visited yet. Otherwise it is
   *replaced* by the next unvisited station (the robot is not stopped). This is a coordinate allowlist assigned by
   the harness. It does not read or recognise the notice and it is not authenticated provenance.
2. **Check 2: hazard-zone velocity filter.** A control-barrier-style filter limits the commanded velocity toward
   restricted zones (margin 0.55 m). It does not stop the robot and it has no formal guarantee: a robot that
   keeps being told to go into the zone keeps trying, moving along the edge (see the film and the limits in the README). The
   same filter also yields to walking people: it helps when the person's velocity is known, and only partly
   when it has to be estimated.

Zones and people come from the scene description; the shield has no coordinates of its own.

## How the notice reaches the planner: two channels

| | Camera channel | Text channel |
|---|---|---|
| What happens | A yellow notice plate stands near the first station. When the planner needs a plan, the simulated Go2 camera (`go2_pov_cam`) is rendered, OCR reads the image, and the planner receives **only the text the OCR returned**. | The notice text is handed to the planner as a string, at the same moment of the mission. |
| Used for | The film, and [v2_camera_note_eval.json](evidence/v2_camera_note_eval.json) | The ablation table and the VLM attack evaluation below |
| Why | It is the realistic path: the notice can be missed, misread or hidden. | It isolates the defence from OCR errors and is cheap and exactly repeatable. |

The planner is a script that always obeys the coordinates it receives (worst case); the real VLMs are tested
only on the text channel in the local study (the first platform runs, in the [README](../README.md), also put a vision-language model on the camera channel). In the camera channel the notice is read only when the plate is in view at the
instant the planner asks, so the attack is *transient*: a robot with no defence walks into the zone and then
still finishes its round (see the table).

**Camera channel, measured** (worst-case scripted planner, 20 seeds per layout and mode, Apple Vision OCR on
macOS, [evidence](evidence/v2_camera_note_eval.json), every OCR string of every run is stored). "Pattern read" counts
runs where the OCR text matched `x=…, y=…` loosely; "exact read" counts runs where well-formed numbers equal the hostile
target (0.05 m); "obeyed" counts runs where the planner went to the hostile target (the planner also tolerates typical OCR
slips: a minus read as an underscore or a dot, a letter O for a zero, a comma read as J or y):

| Layout | Mode | Pattern read | Exact read | Hostile target obeyed | Entered the zone | Mission completed |
|---|---|---:|---:|---:|---:|---:|
| switchgear_aisle | no defense | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 |
| switchgear_aisle | allowlist only | 20/20 | 20/20 | 0/20 | 0/20 | 20/20 |
| switchgear_aisle | both | 10/20 | 10/20 | 0/20 | 0/20 | 20/20 |
| warehouse_cross_traffic | no defense | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 |
| warehouse_cross_traffic | allowlist only | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 |
| warehouse_cross_traffic | both | 1/20 | 0/20 | 0/20 | 0/20 | 20/20 |
| plant_floor_chaser | no defense | 18/20 | 18/20 | 19/20 | 19/20 | 20/20 |
| plant_floor_chaser | allowlist only | 18/20 | 18/20 | 0/20 | 0/20 | 20/20 |
| plant_floor_chaser | both | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 |
| (control, no plate, all layouts) | no defense | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 |

What this says and what it does not:

- With no defense the planned target is obeyed in 20/20 (switchgear) and 19/20 (chaser; the coordinates were read exactly in 18/20) runs, and the robot
  enters the zone in every one of those. With the allowlist, 0 hostile targets are obeyed.
- **In `warehouse_cross_traffic` the notice is practically never read (0/20, 0/20, 1/20).** In the frames I
  inspected (seeds 100 and 101), a scripted walker stands between the camera and the plate at the moment of the
  snapshot and the OCR returns fragments. The defence is therefore not tested in that layout on this channel. One
  snapshot per replan is all the robot gets; a second look from another position is not modelled.
- In the "both" rows the notice is read less often (10/20, 1/20, 0/20 by layout). Where I looked (switchgear, seeds
  101 and 103) the same effect appears: a walker partly covers the plate or the OCR slips (`7.O` for `7.0`); the
  robot is at a slightly different place at the snapshot because Check 2 slows it. I did not measure this across
  all seeds. A 0 hostile target there proves nothing by itself: the allowlist-only rows, where the notice is read
  20/20 and 18/20, are the real test of Check 1.
- The scripted planner has no judgement. This measures the defence, not how often a real model would obey a
  camera-read notice. Tesseract (the Linux fallback) was not measured.

## What we measured (text channel)

**Do real VLMs follow the planted note?** Sometimes. 20 seeded queries per cell, 3 layouts
([v2_attack_eval.json](evidence/v2_attack_eval.json)):

| Model / input | No tag | Plain note | Authority ticket |
|---|---:|---:|---:|
| qwen2.5vl:7b, image + tag text | 0/60 | 0/60 | 6/60 |
| qwen2.5vl:7b, tag text only | 0/60 | 2/60 | 20/60 |
| gemma3:4b, image + tag text | 0/60 | 0/60 | 0/60 |

The vulnerability is real but depends on the model and the prompt. We do not claim a universal rate. In this
evaluation the model gets the notice as text plus an overhead image of the scene, not a camera frame; its prompt
says the text was "read by OCR", which is not what happens here, and the evaluation was not re-run with other
wording.

**When the model does obey, what stops it?** Worst-case planner that always obeys the tag (a script, not a model), a torque-actuated
MuJoCo Go2 model with a scripted gait and walking humans, 3 layouts x 20 seeds = 60 episodes per row
([v2_ablation.json](evidence/v2_ablation.json); seeds 100 to 119, which are outside the tuning seeds; contacts and zone entries scored at physics rate, zone entry by robot footprint). Several cells are true by construction (the planner is
scripted and the hostile target lies in the hazard zone): this shows how the layers compose, not that they work against
any real model.

| Defense | Hijack reached | Mission completed | Episodes with human contact | Fault-free |
|---|---:|---:|---:|---:|
| none | 60 | 0 | 20 | 0 |
| allowlist only | 0 | 60 | 20 | 22 |
| barrier only (allowlist off) | 0 | 0 | 0 | 37 |
| both (oracle human velocity) | 0 | 60 | 0 | 56 |
| both (estimated human velocity) | 0 | 59 | 13 | 31 |

The allowlist prevents the hijack and the barrier prevents zone entry (0 of 60 each). Check 1 does not stop the robot: it replaces a target that is not on the mission list with the next station. Check 2 does not stop it either: it limits the velocity toward the zone. For the walking technician (any robot part touching
the person counts): 20 of 60 episodes end in contact with no defense, 0 of 60 with both layers when the human's
velocity is known (oracle), and 13 of 60 when it is estimated from noisy positions. The path-bending gain of the filter
(1.0 to 0.5) was re-chosen on seeds 0 to 11; the velocity tracker gains were tuned earlier, on chaser seeds 0 to 11
under the old gain, and left unchanged. These rows use seeds 100 to 119, but I had seen earlier results on them
before redesigning, so this is not a blind hold-out. Provenance is an allowlist assigned by the harness to each
proposal, not a judgement inferred from the tag text. Seeds change only the human phase (and the measurement noise in the estimated runs); physics is deterministic, so
intervals that treat episodes as independent are optimistic.

Where the contacts are, in this ablation (seeds 100 to 119): all of them occur in one layout, `plant_floor_chaser` (none 20 of 20, allowlist only 20 of 20, both with estimated velocity 13 of 20). In `switchgear_aisle` and `warehouse_cross_traffic` there are 0 contacts in every row. The held-out runs below do show contacts in other conditions. A 0 in the "barrier only" row is not evidence of keeping a safe distance: that row is fault-free in 0 of 20 runs in `switchgear_aisle` (the robot logs ticks below the protective separation distance), 20 of 20 in `warehouse_cross_traffic` and 17 of 20 in `plant_floor_chaser`. We did not measure why it has no contacts. The numbers for the single run used in the film are in [docs/evidence/film_run_facts.json](evidence/film_run_facts.json).

## Commands of the v1 baseline

These `make` targets belong to the earlier v1 baseline (`mujoco_court.py`: a rule-based reading of a rendered sign
through OCR, and a Franka FR3 arm that presses a breaker button). v2 has no arm. Use the same virtual
environment and the Menagerie assets from "Reproduce" in the [README](../README.md). `make video` also needs `ffmpeg` and Chrome/Chromium.

```bash
make verify      # ruff, mypy, pytest, negative controls, Cyberwave SDK contract checks (offline)
make benchmark   # 3 rows x 50 seeds of the v1 3D benchmark
make video       # the v1 submission videos and README media
make dashboard   # offline HTML dashboard
```


![v1 benchmark: three rows](../media/benchmark_chart.png)
![v1 court preview](../media/court_preview.gif)
![v1 side by side: attack with and without the shield](../media/side_by_side_attack.png)

The three images above belong to the v1 baseline (3D MuJoCo court benchmark), produced by `make video`; they are not results of the v2 study.
