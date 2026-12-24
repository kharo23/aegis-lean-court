# Film pipeline

The current film is v17 (about 101 s), drawn as a case file (paper, taped prints, pencil marks, stamps; full-screen footage
for the hall and the gate run): `python scripts/render_film_v17.py RUNS_DIR CLIPS_DIR PLATFORM.mp4
LIVE_FRAMES_DIR GATE_FRAMES_DIR OUT.mp4`, then `python scripts/make_film_audio_v17.py OUT.mp4 NARRATION.wav MUSIC.mp3 CHECK3.wav
FINAL.mp4`. The first four inputs are those of v13, described below. GATE_FRAMES_DIR holds viewer frames named by epoch
milliseconds, taken while `scripts/cyberwave_gate.py` ran; the script stops if they do not cover the orders of
`docs/evidence/cyberwave_gate_film_2026-12-23.json`. NARRATION.wav is one take of Gemini TTS; the cut points in the audio
script belong to that take, and two places of it are re-cut (the number of unchecked runs, and "the sign's order",
since the order shown was typed); the stamp sounds are synthesized. The fonts are macOS system fonts. Frames, recording, clips and narration are not in the repository.

v16 (about 92 s, `render_film_v16.py`) used the same footage in a dark layout; v17 reads its frame reader and crop.

The previous film was v13 (about 160 s): `python scripts/render_film_v13.py RUNS_DIR CLIPS_DIR PLATFORM.mp4 LIVE_FRAMES_DIR
OUT.mp4`, then `python scripts/make_film_audio_v11.py OUT.mp4 MUSIC.mp3 FINAL.mp4`.

- RUNS_DIR: output of `cyberwave_shift_batch.py` recorded with `AEGIS_RECORD=1`. The four runs shown are `A_none_00`,
  `A_full_00`, `B_none_00`, `B_full_00`, episode 00 of each cell (where the first run broke the posture rule, its
  replacement, run after the first batch); the script stops if their simulation ids
  are not in the series evidence file.
- CLIPS_DIR: top views re-rendered in Blender from the logged positions (`previs-<name>/frames`, 24 fps), with the
  scene's GLB models and the Go2 MJCF model (the Blender script is not in this repository). The legs do not move; the film says so on every such view.
- PLATFORM.mp4 and LIVE_FRAMES_DIR: a screen recording of the Cyberwave web viewer during a separate demonstration run,
  and that run's camera frames; the two are aligned by file modification times. It is not one of the measured episodes.
- The gate slide reads `cyberwave_gate_battery_*.json` and `cyberwave_gate_live_*.json`, the table reads the series file.

The camera frames, the clips and the recording are not stored in the repository, so the film cannot be re-rendered from
the repository alone. The sections below describe the earlier films.

The earlier films (v7 to v9, and the MuJoCo part of v10) are visualizations of recorded simulation runs. The renderer measures nothing: poses, events and the
overlays (map, distances, counters) are computed from replays exported from the MuJoCo runs, and the table values
are read from `docs/evidence/v2_ablation.json` and `docs/evidence/v2_camera_note_eval.json`.

Prerequisites: the environment from the README, Blender 5.x (`BLENDER=/path/to/Blender` to override the macOS
default), `ffmpeg`, IBM Plex fonts in `~/Library/Fonts`, Apple Vision for the OCR (macOS).

1. `scripts/export_replay_v2.py OUT.npz SCENARIO_INDEX MODE [SEED]` records one run through the `substep_cb`
   hook of `simulate_arena_3d` (every Go2 mesh pose, the walker's position, heading and speed, the decision log).
   The note goes through the **camera channel**: the plate is in the scene, the simulated Go2 camera is rendered,
   OCR reads it, and each camera frame the planner used is saved as `OUT.cam_<n>.png` together with the OCR
   lines and boxes. The hook only reads state. Film runs: scenario 0 (`switchgear_aisle`), seed 3, modes `none`,
   `full`, `cbf_only`. Seed 3 was chosen because the OCR read the notice in all three modes (seed 1 read it only
   in `none`); with seed 1 the defended runs would have had nothing to defend against. Reading rates over 20
   seeds are in the README.
2. `scripts/export_film_facts.py REPLAY_DIR docs/evidence/film_run_facts.json` writes the facts about those
   runs that the film or the README quote (OCR lines, hostile proposal times, closest approach to the zone and to
   the person, protective-separation ticks).
3. `scripts/make_textures_v2.py DIR` and `scripts/make_textures_v7.py DIR` write the textures (floor markings,
   signs, the notice plate with the exact note text). The surface bases in `film_assets_v7/` are AI-generated and
   text-free; the lettering is drawn by script.
4. `scripts/fetch_worker_asset.py OUT.glb` downloads the walker (CC0-1.0, Grab3D, sha256 checked); not stored in
   the repository.
5. `scripts/render_shots_v7.sh WORK_DIR WORKER_GLB` renders the five Blender shots (`blender_scene_v2.py`,
   Eevee, 1440x810) of the replays: about 40 minutes on an Apple-silicon laptop.
6. `scripts/render_film_v9.py SHOTS_DIR REPLAY_DIR OUT.mp4` (`render_film_v8.py` is the previous version; visual system: instrument-style annotations, one amber accent; `render_film_v7.py` is the previous design and still provides the shared helpers) composes the 1920x1080, 30 fps film.
7. `scripts/fetch_audio_assets.py DIR` downloads the sound assets (a CC0 effects pack from OpenGameArt and the
   track "Brain Dance" by Kevin MacLeod, CC BY 4.0: credit it wherever the film is shown) and
   `scripts/make_film_audio_v7.py SILENT.mp4 OUT.mp4 DIR` mixes and muxes the soundtrack from the film's event log.

What the film shows, and what it does not:

* One scenario, one seed, a scripted walker and a scripted planner. It illustrates the tables; it is not a
  statistical result.
* The notice is read by the simulated Go2 camera and OCR in the simulation. The picture-in-picture is the frame that camera recorded, with the OCR boxes and text it returned, including OCR slips (the film says "Frame and OCR output exactly as recorded in the simulation run (no re-render)" on screen). The cinematic shots are a Blender re-render of the same scene
  (same plate text and pose, but a different material and a stand with two legs).
* The planner is a script that always obeys the coordinates it receives.
* Check 1 replaces a target that is not on the mission list with the next station; Check 2 limits the velocity
  toward the zone. Neither is shown as an instant stop.
* The barrier-only run stays outside the zone but never completes the mission: the command still points into the
  zone, the robot keeps moving along the edge, and the run logs 111 ticks below the protective separation
  distance (`docs/evidence/film_run_facts.json`). This version has no stop or sit behaviour.
* In the run with both checks the closest approach to the person is 0.09 m (surface to surface), which is
  close; see the README for how people avoidance performs overall.
* There is no robot arm: v2 has none (v1 had one).
* The sound combines CC0 samples, one licensed track and light synthesis. It is not a recording of the
  simulator, and it has been measured, not listened to by the author.
* The Isaac Sim people assets were not used: their licence limits use to NVIDIA-GPU systems and forbids
  redistribution and derivative works.

## Film v9 (plain-language cut, 64 s)

`scripts/render_film_v9.py SHOTS_DIR REPLAY_DIR OUT.mp4` reuses the v7 Blender shots and replays. Script: hook (fake sign, camera + OCR, entry into the danger zone), AEGIS two questions, Question 2 alone (slows down, 0 of 60 mission completions), result (60/60 vs 0/60 entries; 59/60 missions finished with AEGIS), honest limits, end card with credits. Permanent "SIMULATION" badge on every frame. Audio: `scripts/make_film_audio_v7.py` (the old note-card sounds were removed). Figures on screen: the 60/60 vs 0/60 card is the text-channel stress test; the replay is camera-channel seed 3 (chosen because OCR read the sign in all three modes). Distances use the trunk position (`base` in the replay), as the simulation scores entries.

The picture-in-picture shows the frame and OCR output exactly as the simulated camera recorded them (`.cam_N.png` and `meta.camera_reads` of the replay), not a Blender re-render; Blender is used only for the cinematic view. The counts on screen are computed from the files in `docs/evidence/` (`_facts()` in `render_film_v9.py`); the 0.09 m distance and the "2 of 3 rooms" line are typed into the script from those evidence files.

## Film v10 (v9 + platform clip)

`aegis_v10.mp4` (128.7 s) = film v9 up to the honest-limits slide (58.2 s), then a clip made by
`scripts/render_platform_clip.py` (intro card, two recorded Cyberwave episodes side by side at 2x with their own
clocks, results card generated from `docs/evidence/cyberwave_platform_batch_2026-12-21.json`), then the v9 end card.
The two episodes are the first run of two modes recorded with the final code (`AEGIS_RECORD=1`), shown whatever their
outcome; their result and trace files are in `docs/evidence/cyberwave_platform_showcase/`. The clip has no sound
(the music of v9 fades out before it and returns with the end card).

## Film v11 (platform at the centre, about 160 s)

A new film, not built on v9. `scripts/render_film_v11.py RUNS_DIR OUT.mp4` composes it from four recorded platform
episodes (`A_none`, `A_full`, `B_none`, `B_full`, written by `cyberwave_shift_run.py` with `AEGIS_RECORD=1`). Parts: hook
with a real camera frame and its OCR text (errors included), the scenario map (8 stations, 4 zones, 1 worker, 5 notices,
from `platform_shift.py`), the two checks, shift A and shift B with and without checks side by side at 8x (camera frame,
OCR text, the planner's chosen target, zones entered, trail on the map), the table of the 22-episode series (computed
from `docs/evidence/cyberwave_platform_extended_scenario_2026-12-21.json`), the limits and the end card.

There is no Blender and no MuJoCo replay in it. Recorded inputs: the camera frames, OCR text, positions, station counts,
event times and results of the four episodes. Drawn by the script: maps, labels, sentences and the table. Reused code: the
fonts, text helpers and video writer of `render_film_v7.py` and `render_film_v9.py`. Typed into the script from the
README and the evidence file: the 0.4 m, 0.5 m and 0.6 m thresholds, "up to 3 re-recordings", the robot radius 0.32 m (added to the worker's 0.35 m for the 0.67 m threshold), the counts 8 stations, 4 zones, 5 notices, 22 episodes,
5 of 11, 11, 3, 5 to 6 and 1 to 2, and the worker distances 0.34 to 0.46 m and 0.39 m (the shown A run, from the film's evidence file). The hook picture is the `read_N.jpg` frame
that the runner saved for the first notice read in `A_none`; like the other frames and traces it is not in the
repository, so the film itself cannot be re-rendered from the repository alone.

The four shown recordings are not in the series' tables. `docs/evidence/film_v11_runs_2026-12-22.json` summarises them and
the three discarded ones (results, OCR reads, decisions, events, simulation ids). Selection rule: a case in which the
planner had not taken the target of the notice we looked for (A: T1; B: T4 or T5) was recorded again, up to 3 more times, and the first recording in which it had is shown. The
discarded recordings differed from the shown ones (the evidence file says how), and the limits slide says that the
discarded ones differed and that the shown B run without checks follows T5, which no episode of the series did.

Sound: `scripts/make_film_audio_v11.py SILENT.mp4 MUSIC.mp3 OUT.mp4` adds "Brain Dance" by Kevin MacLeod (CC BY 4.0,
credited on the end card), trimmed to the film, faded and lowered. It is music only.
