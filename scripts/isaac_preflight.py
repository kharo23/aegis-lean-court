"""Create a minimal Go2-only environment and ask the platform if it can run on Isaac Sim.

No simulation is started (preflight and scene-bundle request only). Writes the raw answers.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from go2_chaos_arena.cyberwave_scene import _create_or_get_twin, load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")
from cyberwave import Cyberwave  # noqa: E402

cw = Cyberwave()
out: dict = {"steps": {}, "errors": {}}


def rec(name, fn):
    try:
        out["steps"][name] = fn()
    except Exception as exc:  # noqa: BLE001
        out["errors"][name] = {"type": type(exc).__name__, "msg": str(exc)[:900]}
        return None
    return out["steps"][name]


env = rec(
    "create_env",
    lambda: cw.environments.create(
        "aegis-v2-isaac-probe", description="Go2-only environment to check Isaac Sim eligibility"
    ),
)
env_id = str(getattr(env, "uuid", "")) if env else None
out["environment_id"] = env_id
if env_id:
    out["steps"]["create_env"] = {"uuid": env_id, "name": getattr(env, "name", None)}
    go2 = rec("go2_twin", lambda: _create_or_get_twin(cw, "unitree/go2", env_id, "inspector_go2"))
    if go2 is not None:
        out["steps"]["go2_twin"] = {"uuid": str(go2.uuid), "class": type(go2).__name__}
        rec("go2_position", lambda: str(go2.edit_position(x=0.0, y=0.0, z=0.285)))
    sims = cw.environments.simulations
    rec("preflight_1", lambda: sims.preflight(env_id, backend="isaac"))
    rec("request_scene_bundle", lambda: sims.request_scene_bundle(env_id))
    for k in range(40):  # up to ~200 s for the background bundle build
        time.sleep(5)
        pf = rec(f"preflight_poll_{k}", lambda: sims.preflight(env_id, backend="isaac"))
        if isinstance(pf, dict) and (pf.get("bundle") or {}).get("status") in ("ready", "failed"):
            break
    out["final_preflight"] = pf if isinstance(pf, dict) else None
Path(sys.argv[1]).write_text(json.dumps(out, indent=1, default=str))
print(
    json.dumps(
        {
            "env": env_id,
            "errors": list(out["errors"]),
            "final": {
                k: (out.get("final_preflight") or {}).get(k)
                for k in ("enabled", "eligible", "reasons", "blocking_assets", "bundle")
            },
        },
        default=str,
    )
)
