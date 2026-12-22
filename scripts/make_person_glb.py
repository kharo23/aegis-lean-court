# ruff: noqa: E501
"""Blender (background): a simple standing person (1.75 m, torso, legs, arms, head) as GLB for a Cyberwave asset.

Usage: blender -b --python make_person_glb.py -- OUT.glb
Built in platform axes (X, Y, up) and mapped to Blender as (X, -up, Y) because Cyberwave reads glTF up as Z.
Origin on the floor under the feet. High-visibility vest so the front camera shows it clearly.
"""

import sys

import bpy

out = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)


def material(name, rgba):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = rgba
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.8
    return m


vest, trousers, skin, shirt = (
    material("vest", (1.0, 0.45, 0.0, 1)),
    material("trousers", (0.1, 0.12, 0.25, 1)),
    material("skin", (0.85, 0.65, 0.5, 1)),
    material("shirt", (0.9, 0.9, 0.9, 1)),
)


def part(kind, cx, cy, cz, sx, sy, sz, mat):
    loc = (cx, -cz, cy)
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=loc, segments=24, ring_count=12)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.scale = (sx, sz, sy)
    o.data.materials.append(mat)
    bpy.ops.object.shade_smooth()


part("box", -0.09, 0, 0.42, 0.14, 0.16, 0.84, trousers)  # legs
part("box", 0.09, 0, 0.42, 0.14, 0.16, 0.84, trousers)
part("box", 0, 0, 1.12, 0.40, 0.24, 0.56, vest)  # torso with vest
part("box", -0.26, 0, 1.12, 0.10, 0.12, 0.55, shirt)  # arms
part("box", 0.26, 0, 1.12, 0.10, 0.12, 0.55, shirt)
part("sphere", 0, 0, 1.64, 0.22, 0.24, 0.26, skin)  # head
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_apply=True)
print("wrote", out)
