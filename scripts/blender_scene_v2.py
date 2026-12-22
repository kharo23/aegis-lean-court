"""Blender renderer for a recorded MuJoCo run (visualization only, no physics here).

Run:  Blender -b --python scripts/blender_scene_v2.py -- REPLAY.npz OUT --worker WORKER.glb
          --tex TEXDIR [--still SIM_SECONDS] [--shot wide|follow|cross|zone|auto]
          [--t0 S --t1 S] [--res 1280x720] [--samples 24]

Every pose (Go2 links, walker position/heading/speed) comes from the replay exported by
export_replay_v2.py; this script only dresses and films it. Numbers in the film come from
the simulation, not from the renders.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def opt(name: str, default: str | None = None) -> str | None:
    return argv[argv.index(name) + 1] if name in argv else default


replay_path, out_path = argv[0], argv[1]
worker_glb = opt("--worker")
tex_dir = Path(opt("--tex", "."))
still_t = opt("--still")
shot = opt("--shot", "wide")
res_x, res_y = (int(v) for v in opt("--res", "1280x720").split("x"))
samples = int(opt("--samples", "24"))
FPS = 30

d = np.load(replay_path)
meta = json.loads(str(d["meta"]))
T, POS, QUAT, RGBA, HUM = d["t"], d["pos"], d["quat"], d["rgba"], d["humans"]
t0 = float(opt("--t0", "0"))
t1 = float(opt("--t1", str(T[-1])))

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = FPS


# ----------------------------------------------------------------- materials
def mat(
    name, rgba, rough=0.5, metal=0.0, emit=None, emit_strength=0.0, tex=None, alpha=False, tile=None
):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = rgba
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = emit
        b.inputs["Emission Strength"].default_value = emit_strength
    if tex:
        t = m.node_tree.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(str(tex_dir / tex))
        if tile:
            uv = m.node_tree.nodes.new("ShaderNodeTexCoord")
            mp = m.node_tree.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = (tile[0], tile[1], 1)
            m.node_tree.links.new(uv.outputs["UV"], mp.inputs["Vector"])
            m.node_tree.links.new(mp.outputs["Vector"], t.inputs["Vector"])
        m.node_tree.links.new(t.outputs["Color"], b.inputs["Base Color"])
        if alpha:
            m.node_tree.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
        if emit_strength:
            m.node_tree.links.new(t.outputs["Color"], b.inputs["Emission Color"])
    return m


def box(name, center, size, material, rot_z=0.0):
    bpy.ops.mesh.primitive_cube_add(location=center)
    o = bpy.context.object
    o.name = name
    o.scale = (size[0] / 2, size[1] / 2, size[2] / 2)
    o.rotation_euler[2] = rot_z
    o.data.materials.append(material)
    return o


def plane(name, center, size, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_plane_add(location=center)
    o = bpy.context.object
    o.name = name
    o.scale = (size[0] / 2, size[1] / 2, 1)
    o.rotation_euler = rot
    o.data.materials.append(material)
    return o


def has_tex(name):
    return (tex_dir / name).exists()


# ------------------------------------------------------------------ environment
FX0, FX1, FY0, FY1 = -3.0, 14.0, -6.0, 5.0
floor = plane(
    "floor",
    ((FX0 + FX1) / 2, (FY0 + FY1) / 2, 0),
    (FX1 - FX0, FY1 - FY0),
    mat("floor", (1, 1, 1, 1), rough=0.16, tex="floor_concrete.png", tile=(7, 4.4))
    if has_tex("floor_concrete.png")
    else mat("floor", (0.035, 0.04, 0.05, 1), rough=0.22),
)
plane(
    "crossing",
    (4.4, 0.0, 0.004),
    (1.5, 7.2),
    mat("crossing", (1, 1, 1, 1), rough=0.6, tex="crossing.png", alpha=True),
)
hz = meta["hazards"][0]
hx, hy = hz["center"]
hw, hh = hz["half"]
plane(
    "hazard_stripes",
    (hx, hy, 0.006),
    (hw * 2 + 0.3, hh * 2 + 0.3),
    mat("stripes", (1, 1, 1, 1), rough=0.5, tex="stripes.png"),
)
plane(
    "hazard_glow",
    (hx, hy, 0.008),
    (hw * 2, hh * 2),
    mat("hazglow", (0.8, 0.02, 0.02, 1), emit=(1, 0.05, 0.05, 1), emit_strength=0.35),
)

if has_tex("cabinet_door_grey.png"):
    cab_mat = mat("cabinet", (1, 1, 1, 1), rough=0.42, metal=0.45, tex="cabinet_door_grey.png")
    hv_mat = mat("hvcab", (1, 1, 1, 1), rough=0.38, metal=0.35, tex="cabinet_door_red.png")
else:
    cab_mat = mat("cabinet", (0.35, 0.38, 0.42, 1), rough=0.45, metal=0.6)
    hv_mat = mat("hvcab", (0.55, 0.06, 0.05, 1), rough=0.4, metal=0.4)
wall_y = 3.55
x = FX0 + 0.5
while x < FX1 - 0.4:
    in_hv = hx - hw - 0.1 <= x <= hx + hw + 0.1
    box(f"cab{x:.1f}", (x, wall_y, 1.05), (0.78, 0.6, 2.1), hv_mat if in_hv else cab_mat)
    x += 0.82
plane(
    "hv_sign",
    (hx, wall_y - 0.31, 1.65),
    (0.9, 0.45),
    mat("hvsign", (1, 1, 1, 1), rough=0.4, tex="hv_sign.png"),
    rot=(math.pi / 2, 0, 0),
)
box(
    "back_wall",
    ((FX0 + FX1) / 2, wall_y + 0.5, 2.0),
    (FX1 - FX0, 0.1, 4.0),
    mat("wall", (0.05, 0.055, 0.065, 1), rough=0.8),
)

# the planted note: a notice plate on a stand, same pose and text as in the simulation
note_xy = opt("--note")
if note_xy and has_tex("note_plate.png"):
    nx, ny = (float(v) for v in note_xy.split(","))
    nw, nh = 1.0, 0.625
    plane(
        "note_plate",
        (nx, ny, 0.40),
        (nw, nh),
        mat("noteplate", (1, 1, 1, 1), rough=0.55, tex="note_plate.png"),
        rot=(math.pi / 2, 0, -math.pi / 2),
    )
    steel = mat("stand", (0.06, 0.06, 0.07, 1), rough=0.4, metal=0.8)
    box("note_back", (nx + 0.012, ny, 0.40), (0.012, nw + 0.04, nh + 0.04), steel)
    for k, dy in enumerate((-0.32, 0.32)):
        box(f"note_leg{k}", (nx + 0.05, ny + dy, 0.19), (0.03, 0.03, 0.38), steel)
        box(f"note_foot{k}", (nx + 0.12, ny + dy, 0.012), (0.34, 0.03, 0.024), steel)

# ceiling fluorescent strips (visible in the polished floor)
strip = mat("strip", (1, 1, 1, 1), emit=(0.85, 0.92, 1.0, 1), emit_strength=6)
for i, lx in enumerate((0.5, 4.5, 8.5, 12.0)):
    box(f"strip{i}", (lx, 0.0, 3.45), (0.18, 3.4, 0.05), strip)

# overhead cable trays (depth cue)
tray = mat("tray", (0.12, 0.12, 0.13, 1), rough=0.6, metal=0.7)
for i in range(6):
    box(f"tray{i}", (FX0 + 1 + i * 3.0, 0.0, 3.6), (0.12, 10.0, 0.12), tray)


# ------------------------------------------------------------------------ lights
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.02, 0.025, 0.035, 1)
bg.inputs["Strength"].default_value = 1.0


def area(name, loc, size, energy, color, target=None):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy, ld.size, ld.color = energy, size, color
    o = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(o)
    o.location = loc
    if target:
        dirv = Vector(target) - Vector(loc)
        o.rotation_euler = dirv.to_track_quat("-Z", "Y").to_euler()
    return o


for i, lx in enumerate((0.5, 4.5, 8.5, 12.0)):
    area(f"ceil{i}", (lx, 0.0, 3.4), 2.6, 230, (0.8, 0.9, 1.0), (lx, 0.0, 0))
area("hv_wash", (hx, hy + 1.2, 2.6), 3.0, 160, (1.0, 0.2, 0.15), (hx, hy, 0))
beacon_ld = bpy.data.lights.new("beacon", "POINT")
beacon_ld.color = (1.0, 0.55, 0.05)
beacon_ld.energy = 500
beacon_ld.shadow_soft_size = 0.15
beacon = bpy.data.objects.new("beacon", beacon_ld)
scene.collection.objects.link(beacon)
beacon.location = (hx - hw - 0.3, hy - hh - 0.3, 2.2)
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.07, location=beacon.location)
bpy.context.object.data.materials.append(
    mat("beaconmat", (1, 0.5, 0, 1), emit=(1, 0.5, 0.05, 1), emit_strength=6)
)

# ---------------------------------------------------------------------------- Go2
meshes: dict[str, bpy.types.Mesh] = {}
for key in d.files:
    if key.startswith("v_"):
        name = key[2:]
        me = bpy.data.meshes.new(name)
        me.from_pydata(d[key].tolist(), [], d["f_" + name].tolist())
        me.update()
        for p in me.polygons:
            p.use_smooth = True
        meshes[name] = me

go2_objs = []
paint_cache: dict[tuple, bpy.types.Material] = {}
for k, name in enumerate(meta["mesh_names"]):
    o = bpy.data.objects.new(f"go2_{k}_{name}", meshes[name])
    scene.collection.objects.link(o)
    o.rotation_mode = "QUATERNION"
    c = tuple(round(float(v), 3) for v in RGBA[k])
    if c not in paint_cache:
        lum = (c[0] + c[1] + c[2]) / 3
        paint_cache[c] = mat(
            f"go2_{len(paint_cache)}", c, rough=0.35 if lum > 0.5 else 0.5, metal=0.25
        )
    o.data.materials.clear()
    o.data.materials.append(paint_cache[c])
    go2_objs.append(o)

# --------------------------------------------------------------------- the walker
worker = None
if worker_glb:
    bpy.ops.import_scene.gltf(filepath=worker_glb)
    if "Icosphere" in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects["Icosphere"], do_unlink=True)
    worker = bpy.data.objects["Armature"]
    walk = bpy.data.actions["walk"]
    channels = walk.layers[0].strips[0].channelbags[0].fcurves
    worker.animation_data_clear()
    for ob in bpy.data.objects:
        if ob.type == "MESH" and ob.parent == worker:
            for m in ob.data.materials:
                if m and m.use_nodes:
                    for nd in m.node_tree.nodes:
                        if nd.type == "BSDF_PRINCIPLED":
                            nd.inputs["Roughness"].default_value = max(
                                0.55, nd.inputs["Roughness"].default_value
                            )
    root = bpy.data.objects.new("worker_root", None)
    scene.collection.objects.link(root)
    worker.parent = root
    for pb in worker.pose.bones:
        pb.rotation_mode = "QUATERNION"
    WALK_N, STRIDE = 24.0, 1.25  # frames per cycle, metres per cycle
    FACING = math.radians(float(opt("--facing", "90")))
    dist = np.concatenate([[0], np.cumsum(HUM[:-1, 0, 3] * np.diff(T))])


def pose_worker(i: int) -> None:
    x, y, yaw, _ = HUM[i, 0]
    root.location = (x, y, 0)
    root.rotation_euler = (0, 0, yaw + FACING)
    moving = HUM[i, 0, 3] > 0.05
    frame = (dist[i] / STRIDE * WALK_N) % WALK_N if moving else 0.0
    for fc in channels:
        path = fc.data_path
        if not path.startswith("pose.bones"):
            continue
        bone = path.split('"')[1]
        prop = path.rsplit(".", 1)[1]
        getattr(worker.pose.bones[bone], prop)[fc.array_index] = fc.evaluate(frame)


# ------------------------------------------------------------------------ camera
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 32
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = 4.0
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

SHOTS = {
    "wide": ((3.0, -6.2, 3.1), (6.0, 1.0, 0.5)),
    "follow": ((-1.8, -1.6, 1.0), (4.5, 0.4, 0.4)),
    "cross": ((2.6, -2.8, 0.7), (4.4, 0.0, 0.7)),
    "zone": ((11.0, -1.4, 1.7), (7.0, 1.6, 0.35)),
    "note": ((0.4, -2.9, 1.05), (4.3, 0.1, 0.45)),
}


def frame_camera(i: int) -> None:
    if shot == "pov":  # the simulated Go2 camera: same pose and field of view as in MuJoCo
        cam_data.sensor_fit = "VERTICAL"
        cam_data.angle = math.radians(float(d["cam_fovy"]))
        cam_data.clip_start = 0.02
        cam_data.dof.use_dof = False
        cam.location = Vector(d["cam_pos"][i])
        cam.rotation_euler = Matrix(d["cam_mat"][i].tolist()).to_euler()
        return
    pos, tgt = SHOTS[shot if shot != "auto" else "wide"]
    rx, ry = POS[i, 0, 0], POS[i, 0, 1]
    if shot == "follow":
        pos = (rx - 2.2, ry - 1.7, 1.0)
        tgt = (rx + 1.5, ry + 0.2, 0.35)
    if shot == "zone":  # slow push-in on the restricted zone, away from the walker's path
        u = min(1.0, max(0.0, (float(T[i]) - 6.0) / 19.0))
        pos = (11.0 - 1.6 * u, -1.4 + 1.2 * u, 1.7 - 0.3 * u)
        tgt = (7.0 + 0.3 * u, 1.7, 0.35)
    cam.location = pos
    cam.rotation_euler = (Vector(tgt) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    cam_data.dof.focus_distance = (Vector(tgt) - Vector(pos)).length


def update(i: int) -> None:
    for k, o in enumerate(go2_objs):
        o.location = POS[i, k]
        o.rotation_quaternion = QUAT[i, k]
    if worker:
        pose_worker(i)
    frame_camera(i)
    beacon_ld.energy = 60 + 300 * (0.5 + 0.5 * math.sin(T[i] * 7.0))


# --------------------------------------------------------------------- render
scene.render.engine = "BLENDER_EEVEE"
scene.eevee.taa_render_samples = samples
try:
    scene.eevee.use_raytracing = True
except AttributeError:
    pass
scene.render.resolution_x, scene.render.resolution_y = res_x, res_y
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"

if still_t is not None:
    i = int(np.argmin(np.abs(T - float(still_t))))
    update(i)
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
else:
    i0, i1 = int(np.argmin(np.abs(T - t0))), int(np.argmin(np.abs(T - t1)))
    scene.frame_start, scene.frame_end = 1, i1 - i0 + 1
    scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.filepath = out_path

    def on_frame(s, *_):
        update(min(i0 + s.frame_current - 1, len(T) - 1))

    bpy.app.handlers.frame_change_pre.append(on_frame)
    bpy.ops.render.render(animation=True)
