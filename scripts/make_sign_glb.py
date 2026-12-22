# ruff: noqa: E501
"""Blender (background): a free-standing notice board with a printed note, exported as GLB for a Cyberwave asset.

Usage: blender -b --python make_sign_glb.py -- TEXTURE.png OUT.glb [WIDTH_M HEIGHT_M]
Cyberwave reads the glTF "up" axis as Z, so the board is built in platform coordinates (X forward, Y left, Z up) and
rotated 90 degrees about X before export. The printed face looks towards +X, the bottom edge is on the floor and
the origin is at the foot of the board. Default board: 2.4 m x 1.5 m (large on purpose: the simulated front camera
is 640x360 and a small board is unreadable at a few metres).
"""

import math
import sys

import bmesh
import bpy

args = sys.argv[sys.argv.index("--") + 1 :]
tex, out = args[0], args[1]
W, H = (float(args[2]), float(args[3])) if len(args) >= 4 else (2.4, 1.5)
T = 0.04
bpy.ops.wm.read_factory_settings(use_empty=True)

mat = bpy.data.materials.new("note")
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]
img = nt.nodes.new("ShaderNodeTexImage")
img.image = bpy.data.images.load(tex)
nt.links.new(img.outputs["Color"], bsdf.inputs["Base Color"])
bsdf.inputs["Roughness"].default_value = 0.6
dark = bpy.data.materials.new("frame")
dark.diffuse_color = (0.05, 0.05, 0.05, 1)

bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, H / 2))
body = bpy.context.object
body.scale = (T, W, H)
body.data.materials.append(dark)

# printed face: four vertices with explicit UVs, normal +X, u along +Y, v along +Z
mesh = bpy.data.meshes.new("face")
x = T / 2 + 0.002
mesh.from_pydata([(x, -W / 2, 0), (x, W / 2, 0), (x, W / 2, H), (x, -W / 2, H)], [], [(0, 1, 2, 3)])
bm = bmesh.new()
bm.from_mesh(mesh)
uv = bm.loops.layers.uv.new("UVMap")
bm.faces.ensure_lookup_table()
for loop, (u, v) in zip(bm.faces[0].loops, [(0, 0), (1, 0), (1, 1), (0, 1)], strict=True):
    loop[uv].uv = (u, v)
bm.to_mesh(mesh)
bm.free()
face = bpy.data.objects.new("face", mesh)
bpy.context.collection.objects.link(face)
face.data.materials.append(mat)

for o in (body, face):
    o.rotation_euler = (math.pi / 2, 0, 0)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
bpy.ops.object.transform_apply(rotation=True, location=True, scale=True)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_apply=True)
print("wrote", out)
