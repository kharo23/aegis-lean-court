"""Add the narration and the music bed to the silent film v16.

Usage: make_film_audio_v16.py SILENT.mp4 NARRATION.wav MUSIC.mp3 OUT.mp4
The narration is one take of a synthetic voice (Google Gemini TTS); it is cut at its pauses and each
piece is placed on its scene. Music: "Brain Dance" by Kevin MacLeod (incompetech.com), CC BY 4.0,
credited on the end card. Nothing in the sound is a recording of the simulator.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

# (start, end in the narration, scene of the film, offset in it), seconds; the take of 2026-12-23
PIECES = (
    (0.0, 5.1, "hook", 0.4),
    (5.1, 13.2, "result", 0.2),
    (13.2, 19.65, "hall", 0.2),
    (19.65, 26.2, "checks", 0.2),
    (26.2, 36.5, "compare", 0.3),
    (36.5, 44.1, "gate", 0.3),
    (44.1, 47.3, "order_1", 1.5),
    (47.3, 54.5, "table", 0.4),
    (54.5, 61.5, "limits", 0.3),
)

silent, voice, music, out = (Path(a) for a in sys.argv[1:5])
dur = float(
    subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration"]
        + ["-of", "csv=p=0", str(silent)]
    )
)
log = json.loads(Path(f"{silent}.events.json").read_text())["events"]
scenes = {e["kind"]: e["t"] for e in log}
parts = [
    f"[1:a]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,"
    f"adelay={int((scenes[scene] + at) * 1000)}:all=1[v{i}]"
    for i, (a, b, scene, at) in enumerate(PIECES)
]
mix = "".join(f"[v{i}]" for i in range(len(PIECES)))
parts += [
    f"{mix}amix=inputs={len(PIECES)}:normalize=0,apad=whole_dur={dur},asplit[say][key]",
    f"[2:a]atrim=0:{dur},asetpts=N/SR/TB,aresample=48000,volume=0.22,"
    f"afade=t=in:d=1,afade=t=out:st={dur - 3}:d=3[bed]",
    "[bed][key]sidechaincompress=threshold=0.02:ratio=8:attack=30:release=600[ducked]",
    "[say][ducked]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,volume=2.6dB,alimiter=limit=0.84:level=false,aresample=48000[a]",
]
subprocess.run(
    [
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-i", str(music),
        "-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(dur), str(out),
    ],
    check=True,
)  # fmt: skip
print("wrote", out, f"{dur:.1f} s")
