# SPDX-License-Identifier: GPL-3.0-or-later
"""Curves on the surface of a mesh. Uses nothing else of the add-on, so that it can be copied into another one.

A point on a surface is an anchor: three vertex numbers of the base mesh and three barycentric weights. The same
anchor gives the point in any pose. Everything here is in the local space of the mesh."""
import math
import zlib

import numpy as np
from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree


def topology(mesh):
    """A text that changes when vertices or faces are added, removed or renumbered. Positions do not matter."""
    loops = np.zeros(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("vertex_index", loops)
    totals = np.zeros(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_total", totals)
    crc = zlib.crc32(totals.tobytes(), zlib.crc32(loops.tobytes()))
    return "%d:%d:%d" % (len(mesh.vertices), len(mesh.polygons), crc)


def positions(mesh):
    co = np.zeros(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    return co.reshape(-1, 3).astype(float)


def evaluate(anchors, co, tris=None):
    """anchors: array (n, 6). co: vertex positions (v, 3). Returns points and unit normals of the anchor triangles."""
    index = anchors[:, :3].astype(int)
    weight = anchors[:, 3:6]
    corner = co[index]
    points = (corner * weight[:, :, None]).sum(axis=1)
    normal = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    return points, normal / np.where(length > 0, length, 1.0)


class Surface:
    """The base triangles of a mesh with the given vertex positions, ready for ray casts and nearest points."""

    def __init__(self, mesh, co=None):
        self.co = positions(mesh) if co is None else co
        mesh.calc_loop_triangles()
        tris = np.zeros(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", tris)
        self.tris = tris.reshape(-1, 3)
        self.bvh = BVHTree.FromPolygons(self.co.tolist(), self.tris.tolist())
        self.vertex_island = _islands(self.tris, len(self.co))
        self.island = self.vertex_island[self.tris[:, 0]]

    def anchor(self, face, point):
        a, b, c = (Vector(self.co[i]) for i in self.tris[face])
        flat = geometry.intersect_point_tri(point, a, b, c)
        w = geometry.barycentric_transform(flat if flat else geometry.closest_point_on_tri(point, a, b, c), a, b, c,
                                          Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
        w = [min(max(v, 0.0), 1.0) for v in w]
        total = sum(w) or 1.0
        i, j, k = self.tris[face]
        return (float(i), float(j), float(k), w[0] / total, w[1] / total, w[2] / total)

    def normal(self, face):
        a, b, c = (Vector(self.co[i]) for i in self.tris[face])
        return (b - a).cross(c - a).normalized()

    def ray(self, origin, direction):
        """(anchor, face) of the first face under a ray, or None."""
        point, _, face, _ = self.bvh.ray_cast(origin, direction)
        return None if point is None else (self.anchor(face, point), face)

    def nearest(self, point, radius=0.0, facing=None):
        """(point, face) of the nearest face. With facing: among the faces within radius take the nearest one that
        does not look the other way, so that a path does not jump to the back side of a thin part."""
        if facing is not None and radius > 0:
            best = None
            for co, _, face, dist in self.bvh.find_nearest_range(point, radius):
                if (best is None or dist < best[0]) and self.normal(face).dot(facing) > -0.3:
                    best = (dist, co, face)
            if best:
                return best[1], best[2]
        co, _, face, _ = self.bvh.find_nearest(point)
        return co, face


def _islands(tris, count):
    """Number of the connected part for every vertex (the lowest vertex number in it)."""
    labels = np.arange(count)
    while True:
        low = labels[tris].min(axis=1)
        new = labels.copy()
        for k in range(3):
            np.minimum.at(new, labels[tris[:, k]], low)
            np.minimum.at(new, tris[:, k], low)
        new = new[new]
        if (new == labels).all():
            return labels
        labels = new


def _spline(points, closed, step):
    """Centripetal Catmull-Rom through the points, about one sample per step. Gives (segment, sample)."""
    n = len(points)
    out = []
    for i in range(n if closed else n - 1):
        p1, p2 = points[i], points[(i + 1) % n]
        p0 = points[i - 1] if closed or i > 0 else p1 * 2 - p2
        p3 = points[(i + 2) % n] if closed or i + 2 < n else p2 * 2 - p1
        t1 = max(math.sqrt((p1 - p0).length), 1e-9)
        t2 = t1 + max(math.sqrt((p2 - p1).length), 1e-9)
        t3 = t2 + max(math.sqrt((p3 - p2).length), 1e-9)
        count = max(int(math.ceil((p2 - p1).length / step)), 1)
        for j in range(count):
            t = t1 + (t2 - t1) * j / count
            a1 = p0 * ((t1 - t) / t1) + p1 * (t / t1)
            a2 = p1 * ((t2 - t) / (t2 - t1)) + p2 * ((t - t1) / (t2 - t1))
            a3 = p2 * ((t3 - t) / (t3 - t2)) + p3 * ((t - t2) / (t3 - t2))
            b1 = a1 * ((t2 - t) / t2) + a2 * (t / t2)
            b2 = a2 * ((t3 - t) / (t3 - t1)) + a3 * ((t - t1) / (t3 - t1))
            out.append((i, b1 * ((t2 - t) / (t2 - t1)) + b2 * ((t - t1) / (t2 - t1))))
    if not closed:
        out.append((n - 2, points[-1]))
    return out


def path(surface, controls, closed, step, limit=20000):
    """The dense way through the control anchors (an array (n, 6)). Returns a list of pieces (anchors (m, 6), closed):
    one piece for every connected part of the mesh the way runs over."""
    if len(controls) < 2:
        return []
    points, _ = evaluate(controls, surface.co)
    points = [Vector(p) for p in points]
    closed = closed and len(points) > 2
    rough = sum((points[i] - points[i - 1]).length for i in range(0 if closed else 1, len(points)))
    step = max(step, rough / limit, 1e-9)
    normals = []
    for c in controls:
        i, j, k = (Vector(surface.co[int(v)]) for v in c[:3])
        normals.append((j - i).cross(k - i).normalized())
    islands_of = []
    for c in controls:
        islands_of.append(int(surface.vertex_island[int(c[0])]))
    anchors, islands, previous, part = [], [], normals[0], 0
    for segment, sample in _spline(points, closed, step):
        point, face = surface.nearest(sample, step * 4, previous)
        # between two parts of the mesh there may be air: no stitches there
        if islands_of[segment] != islands_of[(segment + 1) % len(controls)] and (point - sample).length > step * 6:
            part += 1
            continue
        previous = surface.normal(face)
        anchors.append(surface.anchor(face, point))
        islands.append((int(surface.island[face]), part))
    anchors = np.array(anchors).reshape(-1, 6)
    cuts = [i for i in range(1, len(anchors)) if islands[i] != islands[i - 1]]
    if not cuts:
        return [(anchors, closed)] if len(anchors) > 1 else []
    if closed:  # start at a border between two parts
        first = cuts[0]
        anchors = np.roll(anchors, -first, axis=0)
        islands = islands[first:] + islands[:first]
        cuts = [i for i in range(1, len(anchors)) if islands[i] != islands[i - 1]]
    return [(a, False) for a in np.split(anchors, cuts) if len(a) > 1]


def simplify(surface, hits, tolerance, longest):
    """Control anchors of a dense stroke. hits: list of (anchor, face). Returns (anchors (n, 6), closed)."""
    if not hits:
        return np.zeros((0, 6)), False
    anchors = np.array([a for a, _ in hits])
    points, _ = evaluate(anchors, surface.co)
    normals = [surface.normal(f) for _, f in hits]
    length = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))))
    closed = bool(len(points) > 3 and length[-1] > tolerance * 12
                  and np.linalg.norm(points[0] - points[-1]) < tolerance * 3)
    keep = {0, len(points) - 1}
    todo = [(0, len(points) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        chord = points[b] - points[a]
        rel = points[a + 1:b] - points[a]
        t = np.clip(rel @ chord / max(chord @ chord, 1e-18), 0.0, 1.0)
        off = np.linalg.norm(rel - t[:, None] * chord, axis=1)
        worst = int(off.argmax())
        if off[worst] > tolerance:
            mid = a + 1 + worst
        elif length[b] - length[a] > longest or normals[a].dot(normals[b]) < 0.7:
            mid = int(np.searchsorted(length, (length[a] + length[b]) / 2))
            mid = min(max(mid, a + 1), b - 1)
        else:
            continue
        keep.add(mid)
        todo += [(a, mid), (mid, b)]
    keep = sorted(keep)
    if closed and len(keep) > 3:
        if np.linalg.norm(points[keep[-1]] - points[keep[0]]) < tolerance * 3:
            keep.pop()
    elif closed:
        closed = False
    return anchors[keep], closed
