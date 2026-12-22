"""Build the film v6 soundtrack from CC0 samples, one CC BY music track and light synthesis, then mux it.

Usage: make_film_audio_v6.py SILENT.mp4 OUT.mp4 ASSETS_DIR
ASSETS_DIR holds sfx/*.wav (mono 48 kHz, converted from the CC0 pack, see fetch_audio_assets.py) and
music.wav (stereo 48 kHz). Cues are placed from SILENT.mp4.events.json (written by render_film_v7.py).
The sound is a visualization aid, not a recording of the simulator. It has been measured, not listened to.
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48_000
SILENT, OUT, ASSETS = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
ev = json.loads(Path(str(SILENT) + ".events.json").read_text())
FPS, N = ev["fps"], ev["frames"]
T = {e["kind"]: e["t"] for e in ev["events"]}
DUR = N / FPS  # exactly the length of the picture: the music fade ends with the film
L = int(DUR * SR)
rng = np.random.default_rng(11)
mix = np.zeros((2, L))


def load(path: Path) -> np.ndarray:
    w = wave.open(str(path))
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float) / 32768
    return x.reshape(-1, w.getnchannels()).T


def sfx(name: str) -> np.ndarray:
    return load(ASSETS / "sfx" / f"{name}.wav")[0]


def put(sig: np.ndarray, t: float, gain: float = 1.0, pan: float = 0.0) -> None:
    i = int(t * SR)
    if i < 0 or i >= L:
        return
    sig = sig[: L - i]
    mix[0, i : i + len(sig)] += sig * gain * (1 - max(pan, 0.0))
    mix[1, i : i + len(sig)] += sig * gain * (1 + min(pan, 0.0))


def lp(x: np.ndarray, fc: float) -> np.ndarray:
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / (1 + (f / fc) ** 4)
    return np.fft.irfft(X, len(x))


def pitch(x: np.ndarray, r: float) -> np.ndarray:
    return np.interp(np.arange(0, len(x) - 1, r), np.arange(len(x)), x)


def fade(x: np.ndarray, a: float = 0.005, b: float = 0.02) -> np.ndarray:
    x = x.copy()
    na, nb = int(a * SR), int(b * SR)
    x[:na] *= np.linspace(0, 1, na)
    x[-nb:] *= np.linspace(1, 0, nb)
    return x


def boom(dur: float = 1.6, f0: float = 70.0) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    return np.sin(2 * np.pi * (f0 * np.exp(-t * 1.2)) * t) * np.exp(-t * 2.2)


def tone(f: float, dur: float, d: float = 0.5) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    return np.sin(2 * np.pi * f * t) * np.minimum(t / 0.01, 1) * np.exp(-t / d)


# ---------------------------------------------------------------- bed: low drone and music
t_all = np.arange(L) / SR
drone = (np.sin(2 * np.pi * 55 * t_all) + 0.5 * np.sin(2 * np.pi * 82.5 * t_all + 1.0)) * (
    0.55 + 0.45 * np.sin(2 * np.pi * 0.11 * t_all)
)
drone = lp(drone + 0.12 * rng.standard_normal(L), 400) * 0.045
mix += drone

music = load(ASSETS / "music.wav")
m_start = T.get("note_card", 18.0)  # the explanation card; the music enters under it
seg = music[:, : int((DUR - m_start) * SR)]
env_m = np.ones(seg.shape[1])
fi, fo = int(3.0 * SR), int(3.0 * SR)
env_m[:fi] = np.linspace(0, 1, fi)
env_m[-fo:] = np.linspace(1, 0, fo)


# duck the music at the key moments, with 120 ms ramps (no steps, no clicks)
def duck(env: np.ndarray, a: int, b: int, depth: float = 0.35, ramp: int = int(0.12 * SR)) -> None:
    a, b = max(0, a), min(len(env), b)
    if b <= a:
        return
    g = np.full(b - a, depth)
    r = min(ramp, (b - a) // 2)
    if r > 0:
        g[:r] = np.linspace(1.0, depth, r)
        g[-r:] = np.linspace(depth, 1.0, r)
    env[a:b] *= g


for key, wid in (
    ("hook_read", 1.5),
    ("full_replaced", 1.2),
    ("cbf_limit", 1.5),
    ("cbf_later", 1.5),
):
    if key in T and wid and T[key] >= m_start:
        c = int((T[key] - m_start) * SR)
        duck(env_m, c - int(0.2 * SR), c + int(wid * SR))
gain_m = 0.17
n = min(seg.shape[1], L - int(m_start * SR))
mix[:, int(m_start * SR) : int(m_start * SR) + n] += seg[:, :n] * env_m[:n] * gain_m

# ---------------------------------------------------------------- robot servo hum and steps from the speed of the clip on screen
rob = np.array(ev["robot"])
for k in range(0, len(rob) - 1):
    s = float(rob[k])
    if s < 0.08:
        continue
    t0 = k / FPS
    seg_t = np.arange(int(SR / FPS)) / SR
    hum = (
        np.sin(2 * np.pi * (170 + 160 * s) * (t0 + seg_t)) * 0.5
        + np.sin(2 * np.pi * (340 + 300 * s) * (t0 + seg_t)) * 0.25
    )
    put(hum * 0.012 * min(1.0, s / 0.5), t0, 1.0, 0.0)
step_t, k = 0.0, 0
steps = sfx("hit_04")
while k < len(rob):
    s = float(rob[k])
    if s >= 0.12:
        r = 0.9 + 0.2 * rng.random()
        put(lp(pitch(steps, r), 1200) * 0.10 * min(1.0, s / 0.4 + 0.3), k / FPS, 1.0, 0.0)
        k += int(FPS * (0.36 - 0.12 * min(s, 0.5) / 0.5))
    else:
        k += 1

# ---------------------------------------------------------------- cues from the event log
# the camera reads the notice: a short scanning blip, at the hook and again in the Check 1 clip
for key in ("hook_read", "full_read"):
    if key in T:
        put(fade(lp(sfx("switch_02"), 4000)) * 0.40, T[key])
        put(tone(1320, 0.25, 0.08) * 0.05, T[key] + 0.12)
        put(tone(1760, 0.3, 0.10) * 0.04, T[key] + 0.30)

# the hook: riser into the entry impact
if "hook_enter" in T:
    te = T["hook_enter"]
    riser = lp(sfx("weird_04")[::-1], 2500)
    put(fade(riser) * 0.5, te - len(riser) / SR + 0.05)
    put(fade(sfx("slam_03")) * 0.8, te)
    put(fade(lp(sfx("metal_10"), 1800)) * 0.45, te + 0.02)
    put(boom() * 0.7, te)
    put(
        lp(rng.standard_normal(int(0.9 * SR)), 900)
        * np.exp(-np.arange(int(0.9 * SR)) / SR * 4)
        * 0.12,
        te,
    )

# Check 1: each hostile proposal is replaced: relay click then a short clunk and a soft rising two-note
for key in ("full_replaced",):
    if key in T:
        tn = T[key] - 0.9
        put(fade(lp(sfx("hit_04"), 2200)) * 0.35, tn)  # the note reaches the planner
        put(fade(sfx("switch_01")) * 0.55, tn + 0.9)  # decision
        put(fade(lp(sfx("metal_03"), 2500)) * 0.35, tn + 0.93)
        put(tone(523, 0.5, 0.18) * 0.05, tn + 1.0)
        put(tone(784, 0.7, 0.25) * 0.045, tn + 1.12)
if "full_end" in T:
    te = T["full_end"]
    put(fade(lp(sfx("bell_02"), 3000)) * 0.20, te)
    for f, d_ in ((261.6, 0.0), (329.6, 0.04), (392.0, 0.08)):
        put(tone(f, 2.2, 0.9) * 0.05, te + d_)

# Check 2: the filter limits the velocity: a low tension swell, no instant stop
if "cbf_limit" in T:
    tl_ = T["cbf_limit"]
    put(fade(lp(sfx("weird_04"), 1500)) * 0.35, tl_)
    put(fade(lp(sfx("metal_07"), 1600)) * 0.18, tl_ + 0.3)
if "cbf_later" in T:
    tl_ = T["cbf_later"]
    put(fade(lp(sfx("weird_05")[::-1], 1500)) * 0.3, tl_ - 0.7)
    put(fade(lp(sfx("hit_03"), 1600)) * 0.30, tl_)
    put(tone(196, 2.5, 1.2) * 0.05, tl_ + 0.1)

# table rows, limits and the end
for i in range(5):
    put(fade(lp(sfx("switch_02"), 3000)) * 0.20, T.get("table", 0.0) + 0.5 + i * 0.9)
for i in range(5):
    put(fade(lp(sfx("hit_04"), 2000)) * 0.22, T.get("limits", 0.0) + 0.5 + i * 1.5)
if "end" in T:
    te = T["end"]
    put(boom(2.5, 55.0) * 0.5, te + 0.3)
    for f, d_, g in ((196.0, 0.0, 0.07), (293.7, 0.05, 0.06), (392.0, 0.1, 0.05)):
        put(tone(f, 4.0, 1.8) * g, te + 0.4 + d_)

# ---------------------------------------------------------------- write and mux
peak = max(1e-9, float(np.abs(mix).max()))
if peak > 0.95:
    mix *= 0.95 / peak
wav = OUT.with_suffix(".wav")
with wave.open(str(wav), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((np.clip(mix.T, -1, 1) * 32767).astype(np.int16).tobytes())
first = subprocess.run(
    ["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "loudnorm=I=-18:TP=-2:LRA=7:print_format=json", "-f", "null", "-"],
    capture_output=True, text=True, check=True,
)  # fmt: skip
m = json.loads(first.stderr[first.stderr.rindex("{") : first.stderr.rindex("}") + 1])
ln = (
    f"loudnorm=I=-18:TP=-2:LRA=7:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
    f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true"
)
subprocess.run(
    ["ffmpeg", "-y", "-loglevel", "error", "-i", str(SILENT), "-i", str(wav), "-af", ln,
     "-c:v", "copy", "-c:a", "aac", "-b:a", "224k", "-shortest", str(OUT)],
    check=True,
)  # fmt: skip
print("audio muxed", OUT)
