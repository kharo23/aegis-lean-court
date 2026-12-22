#!/bin/zsh
# Blender shots for film v7 (needs the replays and textures from export_replay_v2.py / make_textures_v*.py)
# Usage: render_shots_v7.sh WORK_DIR WORKER_GLB      (WORK_DIR holds replay_*.npz and tex/)
cd "$(dirname "$0")/.." || exit 1
D=$1; W=$2
B=${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}
NOTE=$(.venv/bin/python -c "from go2_chaos_arena.dynamic_arena import build_arena_scenarios as b; from go2_chaos_arena.dynamic_court3d import note_pose; (x,y),_=note_pose(b()[0]); print(f'{x},{y}')")
mkdir -p $D/shots
r() { # replay name shot t0 t1
  $B -b --python scripts/blender_scene_v2.py -- $D/replay_$1.npz $D/shots/$2.mp4 --worker $W --tex $D/tex --shot $3 --no-prop --note $NOTE --res 1440x810 --samples 16 --t0 $4 --t1 $5 > $D/shots/$2.log 2>&1
  echo "$2 done $(date +%T)" >> $D/shots/PROGRESS
}
r none note_none note 3.5 10.5
r none zone_none zone 8 26
r full zone_full zone 8 24.6
r cbf_only zone_cbf_a zone 8 34
r cbf_only zone_cbf_b zone 138 146
echo ok > $D/shots/DONE
