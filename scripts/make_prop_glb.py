# ruff: noqa: E501
"""Blender (background): compose CC0 models (see fetch_scene_assets.py) into one prop group of the warehouse, as GLB.

Usage: blender -b --factory-startup --python make_prop_glb.py -- KIND ASSET_DIR OUT.glb
Every group becomes one platform asset (one convex solid for collision), so a group stays compact. Coordinates are local
platform metres (X, Y, up), origin at the centre of the footprint on the floor, front towards -Y. The result is rotated
90 degrees about X because Cyberwave reads the glTF "up" axis as Z.
"""

import math
import sys
from pathlib import Path

import bpy
import mathutils

kind, src, out = sys.argv[sys.argv.index("--") + 1 :]
SRC = Path(src)
bpy.ops.wm.read_factory_settings(use_empty=True)


def bounds(objs):
    pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
    return ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])


def stand(arm):
    """Replace the run/walk animation with a relaxed standing pose: rest pose with the upper and fore arms hanging."""
    arm.animation_data_clear()
    for pb in arm.pose.bones:
        pb.matrix_basis = mathutils.Matrix.Identity(4)
    bpy.context.view_layer.update()
    for name, side in (("LeftArm", 1), ("RightArm", -1), ("LeftForeArm", 1), ("RightForeArm", -1)):
        pb = arm.pose.bones[name]
        world = arm.matrix_world @ pb.matrix
        head = world.translation
        along = (arm.matrix_world @ pb.tail - head).normalized()
        out_x = (
            side
            if (arm.matrix_world @ arm.pose.bones["LeftArm"].head).x
            > (arm.matrix_world @ arm.pose.bones["RightArm"].head).x
            else -side
        )
        want = mathutils.Vector((0.14 * out_x, -0.02, -1.0)).normalized()
        turn = along.rotation_difference(want).to_matrix().to_4x4()
        pb.matrix = arm.matrix_world.inverted() @ (
            mathutils.Matrix.Translation(head) @ turn @ mathutils.Matrix.Translation(-head) @ world
        )
        bpy.context.view_layer.update()


def add(name, x, y, z=0.0, yaw=0.0, scale=1.0, path=None):
    """Import one model, put the centre of its footprint at (x, y) and its lowest point at z."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path or SRC / name / f"{name}.gltf"))
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH" and not o.name.startswith("Icosphere")]
    for arm in [o for o in new if o.type == "ARMATURE"]:
        stand(arm)
    for o in meshes:  # bake parents and armature pose into the mesh
        world = o.matrix_world.copy()
        for m in list(o.modifiers):
            if m.type == "ARMATURE":
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.modifier_apply(modifier=m.name)
        o.parent = None
        o.matrix_world = world
    for o in new:
        if o not in meshes:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.update()
    lo, hi = bounds(meshes)
    centre = mathutils.Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]))
    move = (
        mathutils.Matrix.Translation((x, y, z))
        @ mathutils.Matrix.Rotation(math.radians(yaw), 4, "Z")
        @ mathutils.Matrix.Scale(scale, 4)
        @ mathutils.Matrix.Translation(-centre)
    )
    for o in meshes:
        o.matrix_world = move @ o.matrix_world
    bpy.context.view_layer.update()
    return meshes


if kind == "hv_cabinet":  # two street cabinets side by side with a switch box on one of them
    add("utility_box_02", -0.55, 0, scale=1.45)
    add("utility_box_02", 0.85, 0, scale=1.45)
    add("power_box_01", -0.55, -0.45, z=0.55, scale=1.3)
    add("korean_fire_extinguisher_01", 1.85, -0.1, scale=1.1)
elif kind == "chemicals":  # drums, jerrycans and a gas bottle
    for i, (x, y, yaw) in enumerate(
        ((-0.75, 0.05, 0), (-0.05, 0.15, 70), (0.65, 0.0, 140), (-0.4, -0.5, 30), (0.3, -0.45, 200))
    ):
        add("Barrel_01" if i % 2 else "barrel_03", x, y, yaw=yaw, scale=1.05)
    add("metal_jerrycan", 1.15, -0.35, yaw=20)
    add("metal_jerrycan", 1.4, -0.15, yaw=-35)
    add("propane_tank", -1.25, -0.2, scale=1.2)
elif kind == "pallet_goods":  # stacked crates and cartons
    add("wooden_crate_02", -0.35, 0, scale=1.0)
    add("wooden_crate_02", 0.25, 0, yaw=4)
    add("wooden_crate_02", -0.3, 0, z=0.46, yaw=-6)
    add("wooden_crate_01", 0.22, 0.1, z=0.46, yaw=95)
    add("cardboard_box_01", -0.28, -0.1, z=0.92, yaw=15, scale=1.3)
    add("plastic_crate_02", 0.75, -0.3, yaw=25)
    add("plastic_crate_02", 0.75, -0.3, z=0.25, yaw=-10)
elif kind == "battery_bay":  # generator, fuel cans, gas bottles and a tool cart
    add("portable_generator", -0.5, 0, yaw=10, scale=1.25)
    add("tool_cart", 0.9, 0.05, yaw=-8)
    add("metal_jerrycan", -1.35, -0.1, yaw=40)
    add("propane_tank", -1.65, 0.15)
    add("propane_tank", -1.3, 0.25)
    add("plastic_crate_02", 0.9, 0.05, z=0.96, yaw=5)
elif kind in ("row_north", "row_south"):  # steel racks loaded with cartons and crates, one asset per wall
    for centre in (-9.3, -3.1, 3.1, 9.3) if kind == "row_north" else (-9.75, -3.55, 9.75):
        for i in range(6):
            x = centre - 2.3 + i * 0.92
            add("worn_metal_rack", x, 0, scale=1.25)
            for level, z in enumerate((0.12, 0.90, 1.68)):
                pick = (i * 2 + level) % 4
                if pick == 0:
                    add("plastic_crate_02", x, 0, z=z, yaw=90 if i % 2 else 0, scale=1.3)
                elif pick != 3:
                    add("cardboard_box_01", x - 0.16, 0.0, z=z, yaw=8 * pick, scale=1.25)
                    add("cardboard_box_01", x + 0.28, 0.02, z=z, yaw=-6 * level)
                else:
                    add("wooden_crate_01", x, 0, z=z, yaw=90, scale=0.9)
elif kind == "lamp_row":  # four hanging industrial lamps along the corridor, shades at about 3.4 m
    for x in (-9.0, -3.0, 3.0, 9.0):
        add("hanging_industrial_lamp", x, 0, z=3.3, scale=1.2)
elif kind == "worker":
    add("worker", 0, 0, path=SRC / "worker" / "worker.glb")
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    lo, hi = bounds(meshes)
    k = 1.75 / (hi[2] - lo[2])
    for o in meshes:
        o.matrix_world = mathutils.Matrix.Scale(k, 4) @ o.matrix_world
else:
    raise SystemExit(f"unknown kind {kind}")

bpy.context.view_layer.update()
# Keep the models light: with the source meshes (400k triangles for one rack) the simulation often never started.
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
budget = {"worker": 40000, "row_north": 60000, "row_south": 45000, "lamp_row": 12000}.get(kind, 15000)
tris = sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons)
if tris > budget:
    for o in meshes:
        o.modifiers.new("lighten", "DECIMATE").ratio = budget / tris
for img in bpy.data.images:
    if max(img.size) > 512:
        img.scale(512, 512)
turn = mathutils.Matrix.Rotation(math.pi / 2, 4, "X")
for o in [o for o in bpy.data.objects if o.type == "MESH"]:
    o.matrix_world = turn @ o.matrix_world
lo, hi = bounds([o for o in bpy.data.objects if o.type == "MESH"])
bpy.ops.export_scene.gltf(
    filepath=out,
    export_format="GLB",
    export_apply=True,
    export_animations=False,
    export_image_format="JPEG",
    export_jpeg_quality=85,
)
print("wrote", out, "size", [round(hi[i] - lo[i], 2) for i in range(3)])
