"""Download the sound assets of film v6 and convert them for make_film_audio_v6.py.

Usage: fetch_audio_assets.py OUT_DIR   (needs ffmpeg)
* sfx: "100 CC0 SFX" by rubberduck, OpenGameArt, licence CC0 1.0
  https://opengameart.org/content/100-cc0-sfx
* music: "Brain Dance" by Kevin MacLeod (incompetech.com), licensed under Creative Commons
  Attribution 4.0 (creativecommons.org/licenses/by/4.0). Credit it wherever the film is shown.
The files are not stored in the repository. Nothing here is a recording of the simulator.
"""

from __future__ import annotations

import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

SFX = "https://opengameart.org/sites/default/files/100-CC0-SFX_0.zip"
MUSIC = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Brain%20Dance.mp3"


def main() -> None:
    out = Path(sys.argv[1])
    raw, sfx = out / "raw", out / "sfx"
    raw.mkdir(parents=True, exist_ok=True)
    sfx.mkdir(exist_ok=True)
    urllib.request.urlretrieve(SFX, raw / "sfx.zip")
    urllib.request.urlretrieve(MUSIC, raw / "music.mp3")
    with zipfile.ZipFile(raw / "sfx.zip") as z:
        z.extractall(raw / "sfx")
    for f in (raw / "sfx").glob("*.ogg"):
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(f),
                "-ac",
                "1",
                "-ar",
                "48000",
                str(sfx / f"{f.stem}.wav"),
            ],
            check=True,
        )
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-t",
            "100",
            "-i",
            str(raw / "music.mp3"),
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(out / "music.wav"),
        ],
        check=True,
    )
    print("assets ready in", out)


if __name__ == "__main__":
    main()
