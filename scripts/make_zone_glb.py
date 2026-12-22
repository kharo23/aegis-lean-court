# ruff: noqa: E501
"""Blender (background): a flat danger-zone slab with a hazard border, exported as GLB for a Cyberwave asset.

Usage: blender -b --python make_zone_glb.py -- OUT.glb [HALF_X HALF_Y]
Cyberwave reads the glTF "up" axis as Z, so the shapes are built in platform coordinates (X, Y, up) and mapped to
Blender as (X, -up, Y). The slab is 1 cm high so the Go2 can walk over it: entering the zone is decided by the AEGIS check, not by
a wall. Origin at the centre, on the floor.
"""

import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1 :]
out = args[0]
hx, hy = (float(args[1]), float(args[2])) if len(args) >= 3 else (1.2, 0.8)
bpy.ops.wm.read_factory_settings(use_empty=True)


def material(name: str, rgba: tuple[float, float, float, float]):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = rgba
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.7
    return m


red, amber = material("zone_red", (0.85, 0.12, 0.1, 1)), material("zone_edge", (1.0, 0.76, 0.1, 1))


def box(cx, cy, cz, sx, sy, sz, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, -cz, cy))
    o = bpy.context.object
    o.scale = (sx, sz, sy)
    o.data.materials.append(mat)


box(0, 0, 0.004, 2 * hx, 2 * hy, 0.008, red)
w = 0.06
for cx, cy, sx, sy in (
    (0, hy - w / 2, 2 * hx, w),
    (0, -hy + w / 2, 2 * hx, w),
    (hx - w / 2, 0, w, 2 * hy),
    (-hx + w / 2, 0, w, 2 * hy),
):
    box(cx, cy, 0.0085, sx, sy, 0.002, amber)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_apply=True)
print("wrote", out)
