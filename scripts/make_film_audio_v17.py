"""Add the narration, the music bed and the stamp thuds to the silent film v17.

Usage: make_film_audio_v17.py SILENT.mp4 NARRATION.wav MUSIC.mp3 CHECK3.wav OUT.mp4
CHECK3.wav is a later take of the same voice, one sentence for the scene of check 3.
The narration is one take of a synthetic voice (Google Gemini TTS), cut at its pauses and placed on
the scenes. Two places of the take are re-cut: "eighty" (the runs without checks are 20, not 80) is
replaced by the "twenty" said later in the same sentence, and "sign's" is removed, because the order
shown was typed by the operator. The thuds are synthesized here. Music: "Brain Dance" by Kevin
MacLeod (incompetech.com), CC BY 4.0, credited on the end card.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

# (parts of the take, in seconds, joined in order; scene of the film; offset in it)
PIECES: tuple[tuple[tuple[tuple[float, float], ...], str, float], ...] = (
    (((0.0, 5.1),), "hook", 0.4),
    (((5.1, 5.80), (9.58, 9.97), (6.245, 13.2)), "result", 0.2),
    (((13.2, 19.65),), "hall", 0.2),
    (((19.65, 26.2),), "checks", 0.1),
    (((26.2, 36.5),), "compare", 0.3),
    (((36.5, 44.1),), "gate", 0.3),
    (((44.1, 44.51), (44.95, 47.3)), "order_1", 0.8),
    (((47.3, 54.5),), "table", 0.4),
    (((54.5, 61.5),), "end", 0.6),
)

silent, voice, music, check3, out = (Path(a) for a in sys.argv[1:6])
dur = float(
    subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration"]
        + ["-of", "csv=p=0", str(silent)]
    )
)
events = json.loads(Path(f"{silent}.events.json").read_text())["events"]
scenes = {e["kind"]: e["t"] for e in events if e["kind"] != "stamp"}
stamps = [e["t"] for e in events if e["kind"] == "stamp"]

parts = []
for i, (cuts, scene, at) in enumerate(PIECES):
    names = ""
    for j, (a, b) in enumerate(cuts):
        # 8 ms fades at every cut, so a splice does not click
        parts.append(
            f"[1:a]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,afade=t=in:d=0.008,"
            f"afade=t=out:st={b - a - 0.008:.3f}:d=0.008[c{i}_{j}]"
        )
        names += f"[c{i}_{j}]"
    join = f"concat=n={len(cuts)}:v=0:a=1," if len(cuts) > 1 else ""
    parts.append(f"{names}{join}adelay={int((scenes[scene] + at) * 1000)}:all=1[v{i}]")
later = int((scenes["origin"] + 0.8) * 1000)
parts.append(f"[3:a]aresample=48000,aformat=channel_layouts=mono,adelay={later}:all=1[v{len(PIECES)}]")
mix = "".join(f"[v{i}]" for i in range(len(PIECES) + 1))
for i, at in enumerate(stamps):
    parts.append(
        "aevalsrc='0.8*sin(2*PI*(95-120*t)*t)*exp(-22*t)+0.35*(random(0)-0.5)*exp(-60*t)'"
        f":d=0.3:s=48000,adelay={int((at + 0.12) * 1000)}:all=1[s{i}]"
    )
thuds = "".join(f"[s{i}]" for i in range(len(stamps)))
parts += [
    f"{mix}amix=inputs={len(PIECES) + 1}:normalize=0,apad=whole_dur={dur},asplit[say][key]",
    f"{thuds}amix=inputs={len(stamps)}:normalize=0,apad=whole_dur={dur},volume=0.55[hits]",
    f"[2:a]atrim=0:{dur},asetpts=N/SR/TB,aresample=48000,volume=0.22,"
    f"afade=t=in:d=1,afade=t=out:st={dur - 3}:d=3[bed]",
    "[bed][key]sidechaincompress=threshold=0.02:ratio=8:attack=30:release=600[ducked]",
    "[say][ducked][hits]amix=inputs=3:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,volume=2.6dB,alimiter=limit=0.84:level=false,aresample=48000[a]",
]
subprocess.run(
    [
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-i", str(music),
        "-i", str(check3),
        "-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(dur), str(out),
    ],
    check=True,
)  # fmt: skip
print("wrote", out, f"{dur:.1f} s")
