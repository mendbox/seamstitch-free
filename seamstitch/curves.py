# SPDX-License-Identifier: GPL-3.0-or-later
"""Stitch sets on a curve drawn on the surface. The set object's own mesh is the dense way of the curve (one vertex
per sample, edges in drawing order), the node tree puts it back on the model in every pose.

A curve set leaves seamstitch.source empty, so that released versions leave it alone."""
import bpy
import numpy as np
from mathutils import Vector

from . import surfpath

POINTS = "seamstitch_points"  # on the set: the control anchors, six numbers per point
PLACES = "seamstitch_places"  # and where they were, to find them again after an edit of the mesh
RANK = "ss_r"
# topology of the models, by mesh: hashing a dense mesh on every update of the scene and redraw of the panel is slow
TOPOLOGY = {}


def keeps_order(m):
    """A modifier after which the vertices of the mesh are still the first ones, in the same order."""
    if m.type == "MIRROR":
        return not any(m.use_bisect_axis)
    from .sets import DEFORM
    if m.type == "SOLIDIFY":  # Complex mode builds vertices of its own
        return m.solidify_mode == "EXTRUDE"
    return m.type in DEFORM or m.type in ("SUBSURF", "PARTICLE_SYSTEM")


def follows(source):
    return all(keeps_order(m) for m in source.modifiers if m.show_viewport or m.show_render)


def valid(obj):
    """Are the anchors of the set still good for its model?"""
    mesh = obj.seamstitch.surface.data
    if mesh.is_editmode:
        return True
    key = mesh.name_full, len(mesh.vertices), len(mesh.loops)
    if key not in TOPOLOGY:
        TOPOLOGY[key] = surfpath.topology(mesh)
    return TOPOLOGY[key] == obj.seamstitch.topology


def forget(name=None):
    """A mesh was changed (all of them without a name): hash it again."""
    for key in [k for k in TOPOLOGY if name is None or k[0] == name]:
        del TOPOLOGY[key]


def controls(obj):
    return np.array(obj.get(POINTS, ()), float).reshape(-1, 6)


def step_of(source):
    """Distance between the dense samples, in the local space of the model. It does not depend on the settings of
    the set, so that a changed spacing does not need a new way."""
    from . import sets
    scale = sum(abs(v) for v in source.matrix_world.to_scale()) / 3 or 1.0
    return sets.default_spacing(source) / scale / 4


def store(obj, anchors, closed, surface=None):
    """New control points: the way is computed again. Object mode only."""
    s = obj.seamstitch
    source = s.surface
    surface = surface or surfpath.Surface(source.data)
    anchors = np.asarray(anchors, float).reshape(-1, 6)
    s.closed = bool(closed)
    obj[POINTS] = anchors.ravel().tolist()
    obj[PLACES] = surfpath.evaluate(anchors, surface.co)[0].ravel().tolist() if len(anchors) else []
    forget(source.data.name_full)
    s.topology = surfpath.topology(source.data)
    pieces = surfpath.path(surface, anchors, s.closed, step_of(source))
    write_rail(obj, surface, pieces)


def write_rail(obj, surface, pieces):
    if obj.data.users > 1:  # a linked duplicate gets a way of its own
        obj.data = obj.data.copy()
    mesh = obj.data
    mesh.clear_geometry()
    if not pieces:
        return
    anchors = np.concatenate([a for a, _ in pieces])
    points, _ = surfpath.evaluate(anchors, surface.co)
    edges, start = [], 0
    for a, closed in pieces:
        edges += [(start + i, start + i + 1) for i in range(len(a) - 1)]
        if closed and len(a) > 2:
            edges.append((start + len(a) - 1, start))
        start += len(a)
    mesh.from_pydata(points.tolist(), edges, [])
    for name, kind, field, values in (("ss_a0", "INT", "value", anchors[:, 0].astype(np.int32)),
                                      ("ss_a1", "INT", "value", anchors[:, 1].astype(np.int32)),
                                      ("ss_a2", "INT", "value", anchors[:, 2].astype(np.int32)),
                                      ("ss_w", "FLOAT_VECTOR", "vector", anchors[:, 3:6].ravel().astype(np.float32)),
                                      (RANK, "FLOAT", "value", np.arange(len(anchors), dtype=np.float32))):
        a = mesh.attributes.get(name) or mesh.attributes.new(name, kind, "POINT")
        a.data.foreach_set(field, values)
    mesh.update()


def length(obj):
    """Length of the way in Blender units."""
    mesh = obj.data
    if not len(mesh.edges):
        return 0.0
    edges = np.zeros(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    co = surfpath.positions(mesh)[edges.reshape(-1, 2)]
    world = np.array(obj.seamstitch.surface.matrix_world)[:3, :3]
    return float(np.linalg.norm((co[:, 1] - co[:, 0]) @ world.T, axis=1).sum())


def reproject(obj):
    """After the mesh was edited: put the control points on the nearest faces of the new mesh."""
    surface = surfpath.Surface(obj.seamstitch.surface.data)
    places = np.array(obj.get(PLACES, ()), float).reshape(-1, 3)
    anchors = []
    for p in places:
        point, face = surface.nearest(Vector(p))
        anchors.append(surface.anchor(face, point))
    store(obj, anchors, obj.seamstitch.closed, surface)


def reverse(obj):
    """The curve runs the other way. Object mode only."""
    store(obj, controls(obj)[::-1], obj.seamstitch.closed)


def add(context, source, anchors, closed, surface=None, kind="STRAIGHT"):
    """A new set on a curve. Object mode only."""
    from . import sets
    obj = sets.new_object(context, source, kind)
    s = obj.seamstitch
    s.smoothing = 0
    s.surface = source
    store(obj, anchors, closed, surface)
    s.ready = True
    sets.rebuild(obj)
    return obj
