# SPDX-License-Identifier: GPL-3.0-or-later
"""One stitch as polylines, and polylines as thread tubes. Pure Python.

Axes: x along the seam, y across it, z out of the surface."""
import math

SIDES = 6
STEPS = 6  # points per thread segment


def lines(kind, spacing, length, width):
    l, w, p = length / 2, width / 2, spacing / 2
    if kind == "ZIGZAG":
        return [[(-p, -w), (0.0, w)], [(0.0, w), (p, -w)]]
    return [[(-l, 0.0), (l, 0.0)]]


def tube(paths, thread):
    """(vertices, faces). Every path dips into the surface at both ends, like a sewn thread."""
    verts, faces, radius = [], [], thread / 2
    for a, b in paths:
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy)
        if d <= 0:
            continue
        tx, ty = dx / d, dy / d
        base = len(verts)
        for i in range(STEPS + 1):
            t = i / STEPS
            arch = math.sin(math.pi * t)
            r = radius * (0.45 + 0.55 * math.sqrt(arch))
            cx, cy, cz = a[0] + dx * t, a[1] + dy * t, radius * 1.2 * math.sqrt(arch)
            for k in range(SIDES):
                ang = 2 * math.pi * k / SIDES
                c, s = math.cos(ang) * r, math.sin(ang) * r
                verts.append((cx - ty * c, cy + tx * c, cz + s))
        for i in range(STEPS):
            for k in range(SIDES):
                p, q = base + i * SIDES + k, base + i * SIDES + (k + 1) % SIDES
                faces.append((p, q, q + SIDES, p + SIDES))
        faces.append(tuple(base + k for k in reversed(range(SIDES))))
        faces.append(tuple(base + STEPS * SIDES + k for k in range(SIDES)))
    return verts, faces
