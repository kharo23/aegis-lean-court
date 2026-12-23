# ruff: noqa: E501
"""Blender (background): one piece of the warehouse hall around the 'AEGIS Shift' scenario, exported as GLB.

Usage: blender -b --python make_hall_glb.py -- KIND OUT.glb [ARGS]
  floor  TEXTURE.jpg SIZE_X SIZE_Y       3 mm slab (top at 3 mm, under the 8 mm keep-out slabs), texture mapped over the whole slab
  wall   TEXTURE.jpg LENGTH HEIGHT       a wall 0.3 m thick along X, texture on both long faces
  rack   LENGTH                          pallet rack, 0.9 m deep, 3 m high, with cartons on the shelves
  crates                                 a stack of three crates
Every piece is a separate asset because the platform turns an asset into one convex solid for collision: a single hall
shell would fill the room. Built in platform coordinates (X, Y, up) and mapped to Blender as (X, -up, Y) like the other GLBs.
The origin is at the centre of the footprint, on the floor.
"""

import sys

import bmesh
import bpy

kind, out, *rest = sys.argv[sys.argv.index("--") + 1 :]
bpy.ops.wm.read_factory_settings(use_empty=True)


def flat(name, rgb, rough=0.6, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


def textured(name, path, rough=0.85):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    img = nt.nodes.new("ShaderNodeTexImage")
    img.image = bpy.data.images.load(path)
    nt.links.new(img.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    nt.nodes["Principled BSDF"].inputs["Roughness"].default_value = rough
    return m


def box(cx, cy, cz, sx, sy, sz, mat):
    """Axis-aligned box centred at platform (cx, cy, cz) with platform sizes (sx, sy, sz)."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, -cz, cy))
    o = bpy.context.object
    o.scale = (sx, sz, sy)
    o.data.materials.append(mat)
    return o


def uv_by_extent(o, w, h, axes):
    """Planar UVs over the object's own extent: u along axis0, v along axis1 of the world bounding box."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    uv = bm.loops.layers.uv.verify()
    co = [v.co.copy() for v in bm.verts]
    lo = [min(c[a] for c in co) for a in range(3)]
    hi = [max(c[a] for c in co) for a in range(3)]
    for f in bm.faces:
        for lp in f.loops:
            c = lp.vert.co
            lp[uv].uv = tuple((c[a] - lo[a]) / max(hi[a] - lo[a], 1e-6) for a in axes)
    bm.to_mesh(o.data)
    bm.free()


if kind == "floor":
    tex, sx, sy = rest[0], float(rest[1]), float(rest[2])
    o = box(0, 0, 0.0015, sx, sy, 0.003, textured("floor", tex))
    uv_by_extent(o, sx, sy, (0, 2))  # Blender X = platform X, Blender Z = platform Y
elif kind == "wall":
    tex, ln, ht = rest[0], float(rest[1]), float(rest[2])
    o = box(0, 0, ht / 2, ln, 0.3, ht, textured("wall", tex))
    uv_by_extent(o, ln, ht, (0, 1))
elif kind == "rack":
    ln = float(rest[0])
    steel, orange = (
        flat("upright", (0.12, 0.25, 0.55), 0.5, 0.6),
        flat("beam", (0.9, 0.42, 0.08), 0.5, 0.4),
    )
    cartons = [
        flat(f"carton{i}", c, 0.9)
        for i, c in enumerate(((0.62, 0.47, 0.30), (0.7, 0.55, 0.36), (0.55, 0.42, 0.28)))
    ]
    shelf = flat("board", (0.35, 0.28, 0.2), 0.9)
    n = max(2, int(ln // 2.7) + 1)
    for i in range(n):  # uprights
        x = -ln / 2 + i * ln / (n - 1)
        box(x, -0.4, 1.5, 0.08, 0.06, 3.0, steel)
        box(x, 0.4, 1.5, 0.08, 0.06, 3.0, steel)
    for lvl, z in enumerate((0.25, 1.2, 2.15)):
        box(0, -0.4, z, ln, 0.06, 0.12, orange)
        box(0, 0.4, z, ln, 0.06, 0.12, orange)
        box(0, 0, z + 0.07, ln, 0.84, 0.03, shelf)
        k = int(ln / 0.95)
        for j in range(k):
            x = -ln / 2 + 0.55 + j * 0.95
            if x > ln / 2 - 0.5:
                break
            h = 0.55 + 0.15 * ((j + lvl) % 3)
            box(x, 0, z + 0.085 + h / 2, 0.8, 0.7, h, cartons[(j + lvl) % 3])
elif kind == "crates":
    wood = [
        flat(f"crate{i}", c, 0.9) for i, c in enumerate(((0.55, 0.38, 0.2), (0.48, 0.33, 0.18)))
    ]
    box(0, 0, 0.3, 1.0, 1.0, 0.6, wood[0])
    box(0.1, 0.05, 0.9, 0.8, 0.8, 0.6, wood[1])
    box(1.2, 0.2, 0.3, 0.9, 0.9, 0.6, wood[1])
else:
    raise SystemExit(f"unknown kind {kind}")
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_apply=True)
print("wrote", out)
