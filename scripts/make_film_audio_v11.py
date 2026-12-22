# ruff: noqa: E501
"""Add the music bed to the silent film v11.

Usage: make_film_audio_v11.py SILENT.mp4 MUSIC.mp3 OUT.mp4
Music: "Brain Dance" by Kevin MacLeod (incompetech.com), licensed under Creative Commons Attribution 4.0
(creativecommons.org/licenses/by/4.0), credited on the end card. It is trimmed to the film, faded in and out and
lowered; nothing in the sound is a recording of the simulator.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

silent, music, out = (Path(a) for a in sys.argv[1:4])
dur = float(
    subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(silent),
        ]
    )
)
fade_out = 4.0
subprocess.run(
    [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(silent), "-i", str(music),
        "-filter_complex",
        f"[1:a]atrim=0:{dur:.2f},asetpts=N/SR/TB,volume=0.6,afade=t=in:d=2,afade=t=out:st={dur - fade_out:.2f}:d={fade_out}[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out),
    ],
    check=True,
)  # fmt: skip
print("wrote", out, f"{dur:.1f} s")
