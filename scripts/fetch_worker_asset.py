"""Download the CC0 rigged construction worker used by the Blender film renders.

Usage: fetch_worker_asset.py OUT.glb
Source: Grab3D "Construction Worker" (rigged GLB), licence CC0-1.0. The file is not stored in the
repository; the sha256 below is checked after the download.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

URL = "https://grab3d.com/dl/construction-worker-rigged/construction-worker-rigged.glb"
SHA256 = "4f0a51d4d1108c5b3d70be25be97bce18984a9e0923dc6feb1ec3d63c4154b81"


def main() -> None:
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=60) as r:  # noqa: S310 (fixed https URL)
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if got != SHA256:
        raise SystemExit(f"sha256 mismatch: {got}")
    out.write_bytes(data)
    print("ok", out, len(data), "bytes")


if __name__ == "__main__":
    main()
