# SPDX-License-Identifier: GPL-3.0-or-later
"""One direction for every seam. Pure Python.

Blender cuts the selected edges into curves at every crossing and picks the direction of each curve itself. "Left" and
"right" of a seam depend on that direction. So a number is written on every vertex that grows along its seam, and the
node tree turns round the curves that run against it."""
import numpy as np

STRAIGHT = -0.5  # two edges of a crossing belong to one seam when the angle between them is over 120 degrees


def _partners(edges, co, adj):
    """{(edge, vertex): the edge that continues the same seam through that vertex}."""
    out = {}
    for v, around in adj.items():
        if len(around) == 2:
            pairs = [tuple(around)]
        else:
            ways = {}
            for e in around:
                d = co[edges[e][0] + edges[e][1] - v] - co[v]
                ways[e] = d / (np.linalg.norm(d) or 1.0)
            found = sorted((float(ways[a] @ ways[b]), a, b) for i, a in enumerate(around) for b in around[i + 1:])
            pairs, taken = [], set()
            for dot, a, b in found:
                if dot < STRAIGHT and a not in taken and b not in taken:
                    pairs.append((a, b))
                    taken.update((a, b))
        for a, b in pairs:
            out[a, v], out[b, v] = b, a
    return out


def _backwards(path, co):
    """Seams run from bottom to top (then by x, then by y), closed ones counterclockwise."""
    if path[0] != path[-1]:
        key = lambda v: tuple(np.round(co[v][[2, 0, 1]], 5))
        return key(path[-1]) < key(path[0])
    p = co[path[:-1]] - co[path[:-1]].mean(axis=0)
    area = np.cross(p, np.roll(p, -1, axis=0)).sum(axis=0)
    for axis in (2, 1, 0):  # seen from above, else from the front, else from the side
        if abs(area[axis]) > 0.3 * np.linalg.norm(area):
            return area[axis] < 0
    return False


def seams(edges, co):
    """Vertex paths, each one seam, already turned the right way."""
    adj = {}
    for e, (a, b) in enumerate(edges):
        adj.setdefault(a, []).append(e)
        adj.setdefault(b, []).append(e)
    partner = _partners(edges, co, adj)
    used, paths = set(), []
    ends = [(e, v) for e, pair in enumerate(edges) for v in pair if (e, v) not in partner]
    for e, v in ends + [(e, edges[e][0]) for e in range(len(edges))]:  # open seams first, then closed ones
        if e in used:
            continue
        path = [v]
        while e is not None and e not in used:
            used.add(e)
            v = edges[e][0] + edges[e][1] - v
            path.append(v)
            e = partner.get((e, v))
        paths.append(path[::-1] if _backwards(path, co) else path)
    return paths


def _chains(adj, edges):
    """{vertex inside a chain: number of edges of that chain}. Chains end where a vertex has not two edges."""
    out = {}
    for v, around in adj.items():
        if len(around) != 2 or v in out:
            continue
        inside, ends = {v}, 0
        for e in around:
            w = edges[e][0] + edges[e][1] - v
            while len(adj[w]) == 2 and w not in inside:
                inside.add(w)
                e = adj[w][0] + adj[w][1] - e
                w = edges[e][0] + edges[e][1] - w
            ends += w not in inside
        out.update(dict.fromkeys(inside, len(inside) + (1 if ends else 0)))
    return out


def ranks(edges, co):
    """{vertex: number} that grows along every seam, also where seams cross."""
    after, before, waiting = {}, {}, {}
    for path in seams(edges, co):
        for a, b in zip(path, path[1:]):
            after.setdefault(a, []).append(b)
            after.setdefault(b, [])
            before.setdefault(b, []).append(a)
            before.setdefault(a, [])
            waiting[b] = waiting.get(b, 0) + 1
            waiting.setdefault(a, 0)
    adj = {}
    for e, (a, b) in enumerate(edges):
        adj.setdefault(a, []).append(e)
        adj.setdefault(b, []).append(e)
    chain = _chains(adj, edges)
    rank = dict.fromkeys(after, 1)
    free = [v for v in after if not waiting[v]]
    done, rest = set(), iter(sorted(after))
    stuck = next(rest, None)
    while len(done) < len(after):
        if not free:
            # a ring has no first vertex. Walk against the seams until the walk meets itself: that is a ring.
            # It is cut inside its longest chain, where one step back does no harm
            while stuck in done:
                stuck = next(rest)
            walk, seen, v = [], {}, stuck
            while v not in seen:
                seen[v] = len(walk)
                walk.append(v)
                v = next(p for p in before[v] if p not in done)
            free.append(max(walk[seen[v]:], key=lambda w: (chain.get(w, 0), -w)))
        v = free.pop()
        if v in done:
            continue
        done.add(v)
        for w in after[v]:
            if w not in done:
                rank[w] = max(rank[w], rank[v] + 1)
                waiting[w] -= 1
                if not waiting[w]:
                    free.append(w)
    return rank
