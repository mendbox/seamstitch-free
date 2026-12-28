# SPDX-License-Identifier: GPL-3.0-or-later
"""A stitch set: an object with the node tree, the hidden mesh of one stitch, the thread material, and a boolean
edge attribute on the source mesh."""
import uuid

import bmesh
import bpy
import numpy as np
from bpy.app.handlers import persistent

from . import const, nodes, order, shapes

try:
    from . import full
except ImportError:
    full = None


def paid(kind):
    return next(p for i, _, p in const.TYPES if i == kind)


def modifier(obj):
    """Our modifier among the ones of the object, by the mark on its tree (the name may be changed)."""
    return next((m for m in obj.modifiers if m.type == "NODES" and m.node_group
                 and m.node_group.get("seamstitch")), None)


def lost(source):
    return source is None or not source.users_scene


def of_source(source):
    return [o for o in bpy.context.scene.objects if o.seamstitch.source == source]


def edge_count(source, attr):
    a = source.data.attributes.get(attr)
    if a is None or a.domain != "EDGE":
        return 0
    out = np.zeros(len(a.data), bool)
    a.data.foreach_get("value", out)
    return int(out.sum())


def write_edges(source, attr, mask):
    """Object mode only."""
    a = source.data.attributes.get(attr) or source.data.attributes.new(attr, "BOOLEAN", "EDGE")
    a.data.foreach_set("value", mask)
    _write_order(source.data, attr + const.ORDER, mask)
    source.data.update()


def _write_order(mesh, name, mask):
    edges = np.zeros(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    co = np.zeros(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    values = np.zeros(len(mesh.vertices), np.float32)
    for v, rank in order.ranks(edges.reshape(-1, 2)[np.flatnonzero(mask)].tolist(), co.reshape(-1, 3)).items():
        values[v] = rank
    a = mesh.attributes.get(name) or mesh.attributes.new(name, "FLOAT", "POINT")
    a.data.foreach_set("value", values)


def selected_edges(mesh):
    out = np.zeros(len(mesh.edges), bool)
    mesh.edges.foreach_get("select", out)
    hidden = np.zeros(len(mesh.edges), bool)
    mesh.edges.foreach_get("hide", hidden)
    return out & ~hidden


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    paint(mat, color=color, roughness=0.6)
    return mat


def paint(mat, color=None, roughness=None):
    """Writes only what is given: whatever else the user changed in the material stays."""
    # by type: the name of the node is translated when Blender translates new data
    shader = mat.node_tree.nodes if mat.node_tree else ()
    bsdf = next((n for n in shader if n.type == "BSDF_PRINCIPLED"), None)
    if color is not None:
        mat.diffuse_color = (*color, 1.0)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    if roughness is not None and bsdf:
        bsdf.inputs["Roughness"].default_value = roughness


def thread_material(obj):
    """The material of the set, None if the user removed it."""
    unit = obj.seamstitch.unit
    return unit.data.materials[0] if unit and unit.data.materials else None


def seam_length(source, attr):
    """Length of the edges of a set, in Blender units."""
    mesh = source.data
    world = np.array(source.matrix_world)[:3, :3]
    if mesh.is_editmode:  # the mesh data is empty or old while its edit mesh is open
        bm = bmesh.from_edit_mesh(mesh)
        layer = bm.edges.layers.bool.get(attr)
        if layer is None:
            return 0.0
        ends = np.array([[v.co for v in e.verts] for e in bm.edges if e[layer]]).reshape(-1, 2, 3)
    else:
        a = mesh.attributes.get(attr)
        if a is None or a.domain != "EDGE":
            return 0.0
        used = np.zeros(len(a.data), bool)
        a.data.foreach_get("value", used)
        edges = np.zeros(len(mesh.edges) * 2, np.int32)
        mesh.edges.foreach_get("vertices", edges)
        co = np.zeros(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", co)
        ends = co.reshape(-1, 3)[edges.reshape(-1, 2)[used]]
    return float(np.linalg.norm((ends[:, 1] - ends[:, 0]) @ world.T, axis=1).sum())


def default_spacing(source):
    """In Blender units. Sizes follow the model, so that a doll and a wall both get stitches seen with the whole model
    on screen. A long thin strap: stitches follow its width, not its length."""
    _, mid, big = sorted(source.dimensions)
    return max(min(big, mid * 12) if mid > big * 1e-3 else big, 1e-3) / 45


def unit_extent(obj):
    xs = [v.co.x for v in obj.seamstitch.unit.data.vertices]
    return max(xs) - min(xs) if xs else 0.0


def units_per_mm():
    return 0.001 / bpy.context.scene.unit_settings.scale_length


def rebuild(obj):
    s = obj.seamstitch
    mod = modifier(obj)
    if mod is None or lost(s.source) or s.unit is None:  # converted to a mesh, or the model is gone
        return False
    # a duplicated set gets its own tree, stitch and thread before anything is written
    others = [o for o in bpy.data.objects if o != obj and o.seamstitch.source]
    if any(m.node_group == mod.node_group for o in others for m in o.modifiers if m.type == "NODES"):
        mod.node_group = mod.node_group.copy()
    if any(o.seamstitch.unit == s.unit for o in others):
        unit = s.unit.copy()
        unit.data = s.unit.data.copy()
        for i, mat in enumerate(unit.data.materials):
            unit.data.materials[i] = mat.copy()
        s.unit = unit
    make = shapes.lines if not paid(s.kind) else (full.lines if full else None)
    k = units_per_mm()
    spacing = max(s.spacing * k, seam_length(s.source, s.attr) / const.MAX_STITCHES)
    s.capped = spacing / k if spacing > s.spacing * k * 1.0001 else 0.0
    if make is not None:  # the free edition keeps the mesh of a paid stitch type as it is
        length = min(s.length * k, spacing * 0.95)
        verts, faces = shapes.tube(make(s.kind, spacing, length, s.width * k), s.thread * k,
                                   s.height, s.sink * k, s.segments)
        me = s.unit.data
        me.clear_geometry()
        me.from_pydata(verts, [], faces)
        for poly in me.polygons:
            poly.use_smooth = True
        me.update()
        s.made = spacing
    stretch = 0.0
    if s.kind in const.CONTINUOUS:  # a kept mesh is stretched from the spacing it was made for
        # files of 0.1 do not say what it was: their one kept continuous type, Blanket, is exactly that wide
        stretch = spacing if make is not None else (s.made or unit_extent(obj) or spacing)
    nodes.build(mod.node_group, s.source, s.attr, s.unit, spacing, s.offset * k, stretch, s.smoothing, s.material)
    return True


def apply_style(obj, style):
    """Paid. False if the set cannot be changed."""
    s = obj.seamstitch
    if full is None or modifier(obj) is None or lost(s.source):
        return False
    _, kind, spacing, length, width, thread, height, sink, color, roughness = full.STYLES[style]
    s.ready = False  # one rebuild at the end
    s.kind, s.last_kind, s.note = kind, kind, ""
    s.spacing = default_spacing(s.source) / units_per_mm() * spacing
    s.length, s.width, s.thread = s.spacing * length, s.spacing * width, s.spacing * thread
    s.height, s.sink = height, s.thread * sink
    s.color, s.roughness = color, roughness
    s.ready = True
    if not rebuild(obj):
        return False
    if thread_material(obj):
        paint(thread_material(obj), color=color, roughness=roughness)
    return True


def same_edges(source, mask):
    """Is there a set on exactly these edges already?"""
    for obj in of_source(source):
        a = source.data.attributes.get(obj.seamstitch.attr)
        if a and a.domain == "EDGE" and len(a.data) == len(mask):
            used = np.zeros(len(mask), bool)
            a.data.foreach_get("value", used)
            if (used == mask).all():
                return True
    return False


def _edge_length(source, mask):
    """Median length of the picked edges, in Blender units."""
    mesh = source.data
    world = np.array(source.matrix_world)[:3, :3]
    edges = np.zeros(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    co = np.zeros(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    ends = co.reshape(-1, 3)[edges.reshape(-1, 2)[mask]]
    return float(np.median(np.linalg.norm((ends[:, 1] - ends[:, 0]) @ world.T, axis=1)))


def add(context, source, mask, kind="STRAIGHT"):
    """Object mode only. Returns the new stitch object."""
    attr = new_attr()
    write_edges(source, attr, mask)
    name = source.name + " Stitches"
    obj = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    for coll in source.users_collection or (context.scene.collection,):
        coll.objects.link(obj)
    unit_me = bpy.data.meshes.new(name + " Unit")
    unit_me.materials.append(material("Thread", (0.75, 0.55, 0.2)))
    unit = bpy.data.objects.new(unit_me.name, unit_me)
    obj.lock_location = obj.lock_rotation = obj.lock_scale = (True, True, True)

    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    tree["seamstitch"] = True
    obj.modifiers.new("SeamStitch", "NODES").node_group = tree
    s = obj.seamstitch
    s.unit, s.attr, s.kind, s.last_kind = unit, attr, kind, kind
    s.spacing = default_spacing(source) / units_per_mm()
    s.length = s.spacing * 0.75
    s.thread = s.spacing * 0.32
    s.width = s.spacing * 0.6
    s.offset = 0.0  # on the seam
    # smoothing evens out the small steps of a dense mesh. On edges longer than the stitches it only pulls the
    # stitches away from them, most at the corners
    s.smoothing = 0 if _edge_length(source, mask) > default_spacing(source) * 1.5 else 4
    s.source = source
    s.ready = True
    rebuild(obj)
    return obj


def sharing(obj):
    """Other sets that draw on the same edge attribute: copies of the stitches, or of a model with a linked mesh."""
    s = obj.seamstitch
    return [o for o in bpy.data.objects if o != obj and o.seamstitch.source and s.source
            and o.seamstitch.source.data == s.source.data and o.seamstitch.attr == s.attr]


def new_attr():
    return const.ATTR + uuid.uuid4().hex[:8]  # never reused: joining meshes merges attributes of the same name


def remove(obj):
    s = obj.seamstitch
    source, attr, unit = s.source, s.attr, s.unit
    mod = modifier(obj)
    tree = mod.node_group if mod else None
    if source and not sharing(obj):
        for name in (attr, attr + const.ORDER):
            a = source.data.attributes.get(name)
            if a:
                source.data.attributes.remove(a)
    mesh = obj.data
    bpy.data.objects.remove(obj)
    if not mesh.users:
        bpy.data.meshes.remove(mesh)
    if tree and not tree.users:
        bpy.data.node_groups.remove(tree)
    if unit and unit.users == 0:
        unit_me = unit.data
        mats = list(unit_me.materials)
        bpy.data.objects.remove(unit)
        if not unit_me.users:
            bpy.data.meshes.remove(unit_me)
        for m in mats:
            if m and not m.users:
                bpy.data.materials.remove(m)


def to_mesh(context, obj):
    """A real mesh copy of the stitches, for export. The live set stays. None if there is nothing to copy."""
    mod = modifier(obj)
    if mod is None:
        return None
    tree, shown = mod.node_group, mod.show_viewport
    end = next(n for n in tree.nodes if n.bl_idname == "NodeGroupOutput")
    link = end.inputs[0].links[0]
    real = tree.nodes.new("GeometryNodeRealizeInstances")
    tree.links.new(link.from_socket, real.inputs[0])
    tree.links.new(real.outputs[0], end.inputs[0])
    try:
        mod.show_viewport = True
        context.view_layer.update()
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(context.evaluated_depsgraph_get()))
        mesh.name = obj.name + " Mesh"
    finally:
        mod.show_viewport = shown
        rebuild(obj)
    if not mesh.polygons:
        bpy.data.meshes.remove(mesh)
        return None
    out = bpy.data.objects.new(obj.name + " Mesh", mesh)
    for coll in obj.users_collection:
        coll.objects.link(out)
    out.matrix_world = obj.matrix_world.copy()
    return out


def _stale(obj):
    """A copy made by duplicate or append: shares its tree, or still draws on the original model."""
    s = obj.seamstitch
    mod = modifier(obj)
    if mod is None or lost(s.source):
        return False
    info = next((n for n in mod.node_group.nodes if n.bl_idname == "GeometryNodeObjectInfo"), None)
    return info is None or info.inputs[0].default_value != s.source or mod.node_group.users > 1


@persistent
def refresh_copies(*_args):
    for obj in bpy.data.objects:
        if obj.seamstitch.source and _stale(obj):
            rebuild(obj)
