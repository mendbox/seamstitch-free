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


def tube(paths, thread, height=1.0, sink=0.0, sides=SIDES):
    """(vertices, faces). Every path dips into the surface at both ends, like a sewn thread. height scales the arch,
    sink is the depth of the two ends under the surface."""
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
            up = math.sqrt(arch)
            cx, cy, cz = a[0] + dx * t, a[1] + dy * t, radius * 1.2 * height * up - sink * (1.0 - up)
            for k in range(sides):
                ang = 2 * math.pi * k / sides
                c, s = math.cos(ang) * r, math.sin(ang) * r
                verts.append((cx - ty * c, cy + tx * c, cz + s))
        for i in range(STEPS):
            for k in range(sides):
                p, q = base + i * sides + k, base + i * sides + (k + 1) % sides
                faces.append((p, q, q + sides, p + sides))
        faces.append(tuple(base + k for k in reversed(range(sides))))
        faces.append(tuple(base + STEPS * sides + k for k in range(sides)))
    return verts, faces
