# SPDX-License-Identifier: GPL-3.0-or-later
"""The Geometry Nodes tree of one stitch set. All values are written into the node sockets, so the file works
without the add-on and no modifier input API is needed (it differs between Blender versions)."""
from . import const, curves


class Tree:
    def __init__(self, tree):
        self.t = tree
        self.x = 0

    def node(self, kind, inputs=(), **props):
        n = self.t.nodes.new(kind)
        self.x += 180
        n.location = (self.x, 0)
        for key, value in props.items():
            setattr(n, key, value)
        for key, value in dict(inputs).items():
            sock = n.inputs[key] if isinstance(key, int) else next(s for s in n.inputs if s.name == key and s.enabled)
            if hasattr(value, "is_output"):
                self.t.links.new(value, sock)
            else:
                sock.default_value = value
        return n

    def out(self, kind, inputs=(), name=None, **props):
        n = self.node(kind, inputs, **props)
        return next(s for s in n.outputs if s.enabled and (name is None or s.name == name))

    def math(self, op, a, b=None):
        inputs = {0: a} if b is None else {0: a, 1: b}
        return self.out("ShaderNodeMath", inputs, operation=op)

    def vec(self, op, a, b=None, scale=None):
        inputs = {0: a}
        if b is not None:
            inputs[1] = b
        if scale is not None:
            inputs["Scale"] = scale
        return self.out("ShaderNodeVectorMath", inputs, operation=op)

    def dot(self, a, b):
        return self.out("ShaderNodeVectorMath", {0: a, 1: b}, "Value", operation="DOT_PRODUCT")

    def named(self, name, kind):
        return self.out("GeometryNodeInputNamedAttribute", {"Name": name}, "Attribute", data_type=kind)

    def store(self, geo, name, kind, value):
        return self.out("GeometryNodeStoreNamedAttribute", {"Geometry": geo, "Name": name, "Value": value},
                        data_type=kind, domain="POINT")

    def resample(self, curve, mode, value):
        n = self.node("GeometryNodeResampleCurve", {"Curve": curve})
        if "mode" in n.bl_rna.properties:  # Blender 4.5
            n.mode = mode
        else:
            n.inputs["Mode"].default_value = mode.title()
        sock = next(s for s in n.inputs if s.name == mode.title() and s.enabled)
        if hasattr(value, "is_output"):
            self.t.links.new(value, sock)
        else:
            sock.default_value = value
        return n.outputs[0]


def _rail(t, info, mesh, follow):
    """The drawn way as curves. mesh: the model with ss_n and ss_i."""
    rail = t.node("NodeGroupInput").outputs[0]
    index = [t.named("ss_a%d" % k, "INT") for k in range(3)]

    def sample(value, at, kind):
        return t.out("GeometryNodeSampleIndex", {"Geometry": mesh, "Value": value, "Index": at},
                     data_type=kind, domain="POINT")

    if follow:  # the three corners of the anchor in this pose, mixed by its weights
        weight = t.node("ShaderNodeSeparateXYZ", {0: t.named("ss_w", "FLOAT_VECTOR")}).outputs

        def mix(value):
            total = None
            for k in range(3):
                part = t.vec("SCALE", sample(value, index[k], "FLOAT_VECTOR"), scale=weight[k])
                total = part if total is None else t.vec("ADD", total, part)
            return total

        position = mix(t.out("GeometryNodeInputPosition"))
        normal = t.vec("NORMALIZE", mix(t.named("ss_n", "FLOAT_VECTOR")))
        island = sample(t.named("ss_i", "INT"), index[0], "INT")
    else:  # the way as drawn, moved with the object. The normal is the one of the surface now nearest to it
        place = next(s for s in info.outputs if s.name == "Transform")
        position = t.out("FunctionNodeTransformPoint", {"Vector": t.out("GeometryNodeInputPosition"),
                                                       "Transform": place})
        near = t.out("GeometryNodeSampleNearest", {"Geometry": mesh, "Sample Position": position},
                     domain="POINT")
        normal = sample(t.named("ss_n", "FLOAT_VECTOR"), near, "FLOAT_VECTOR")
        island = sample(t.named("ss_i", "INT"), near, "INT")
    rail = t.store(rail, "ss_n", "FLOAT_VECTOR", normal)
    rail = t.store(rail, "ss_i", "INT", island)
    rail = t.out("GeometryNodeSetPosition", {"Geometry": rail, "Position": position})
    return t.out("GeometryNodeMeshToCurve", {"Mesh": rail})


def build(tree, source, attr, unit, spacing, offset, stretch, smooth, material=None, follow=None):
    """stretch: 0, or the spacing the stitch mesh was made for (a continuous type is stretched to the real one).
    follow: None for a set on edges. For a drawn curve (curves.py) True if the way is put on the model again in
    every pose, False if it only moves with the object."""
    tree.nodes.clear()
    tree.interface.clear()
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    if follow is not None:
        tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t = Tree(tree)

    info = t.node("GeometryNodeObjectInfo", {"Object": source}, transform_space="RELATIVE")
    mesh = next(s for s in info.outputs if s.name == "Geometry")
    normal = t.out("GeometryNodeInputNormal")
    geo = t.store(mesh, "ss_n", "FLOAT_VECTOR", normal)
    # stitches only look for the surface of their own mesh island: a layer above or below must not catch them
    island = t.out("GeometryNodeInputMeshIsland", name="Island Index")
    geo = t.store(geo, "ss_i", "INT", island)
    if follow is not None:
        curve = _rail(t, info, geo, follow)
    else:
        curve = t.out("GeometryNodeMeshToCurve", {"Mesh": geo, "Selection": t.named(attr, "BOOLEAN")})
    # all curves of one seam run the same way, so "beside the seam" is the same side on all of them
    index = t.out("GeometryNodeInputIndex")
    step = t.node("GeometryNodeOffsetPointInCurve", {"Point Index": index, "Offset": 1}).outputs
    rank = t.named(curves.RANK if follow is not None else attr + const.ORDER, "FLOAT")
    ahead = t.out("GeometryNodeFieldAtIndex", {"Index": step["Point Index"], "Value": rank},
                  data_type="FLOAT", domain="POINT")
    climb = t.math("MULTIPLY", t.math("SIGN", t.math("SUBTRACT", ahead, rank)), step["Is Valid Offset"])
    spline = t.node("GeometryNodeCurveOfPoint", {"Point Index": index}).outputs["Curve Index"]
    total = t.out("GeometryNodeAccumulateField", {"Value": climb, "Group ID": spline}, "Total",
                  data_type="FLOAT", domain="POINT")
    curve = t.out("GeometryNodeReverseCurve", {"Curve": curve, "Selection": t.math("LESS_THAN", total, -0.5)})
    if smooth:  # even out the staircase of a seam that runs across the edge flow; the ends stay
        ends = t.out("GeometryNodeCurveEndpointSelection", {"Start Size": 1, "End Size": 1})
        loop = t.out("GeometryNodeInputSplineCyclic")
        pinned = t.math("MULTIPLY", ends, t.math("SUBTRACT", 1.0, loop))  # a closed seam has no ends
        blurred = t.out("GeometryNodeBlurAttribute",
                        {"Value": t.out("GeometryNodeInputPosition"), "Iterations": smooth,
                         "Weight": t.math("SUBTRACT", 1.0, pinned)}, data_type="FLOAT_VECTOR")
        curve = t.out("GeometryNodeSetPosition", {"Geometry": curve, "Position": blurred})
    curve = t.resample(curve, "LENGTH", spacing / 4)

    # move the row sideways over the surface and take the normal of the surface under it
    position = t.out("GeometryNodeInputPosition")
    tangent = t.out("GeometryNodeInputTangent")
    along = t.vec("NORMALIZE", t.named("ss_n", "FLOAT_VECTOR"))
    side = t.vec("NORMALIZE", t.vec("CROSS_PRODUCT", along, tangent))
    moved = t.vec("ADD", position, t.vec("SCALE", side, scale=offset))
    def away(point):
        return t.out("GeometryNodeProximity", {0: mesh, "Group ID": island, "Sample Position": point,
                                              "Sample Group ID": t.named("ss_i", "INT")}, "Distance",
                     target_element="FACES")

    if offset:  # on an open border (a hem) one side is off the mesh: take the side that has a surface
        other = t.vec("ADD", position, t.vec("SCALE", side, scale=-offset))
        flip = t.math("GREATER_THAN", t.math("SUBTRACT", away(moved), away(other)), abs(offset) * 0.4)
        moved = t.out("GeometryNodeSwitch", {"Switch": flip, "False": moved, "True": other}, input_type="VECTOR")
    under = t.out("GeometryNodeSampleNearestSurface", {"Mesh": mesh, "Value": normal, "Sample Position": moved,
                                                      "Group ID": island, "Sample Group ID": t.named("ss_i", "INT")},
                  data_type="FLOAT_VECTOR")
    # a thin solid has its back side close by: keep the seam normal when the sample faces the other way
    agrees = t.math("GREATER_THAN", t.dot(under, along), 0.2)
    chosen = t.out("GeometryNodeSwitch", {"Switch": agrees, "False": along, "True": under}, input_type="VECTOR")
    curve = t.store(curve, "ss_q", "FLOAT_VECTOR", moved)
    moved = t.named("ss_q", "FLOAT_VECTOR")
    curve = t.store(curve, "ss_u", "FLOAT_VECTOR", chosen)
    near = t.out("GeometryNodeProximity", {0: mesh, "Group ID": island, "Sample Position": moved,
                                              "Sample Group ID": t.named("ss_i", "INT")}, "Position", target_element="FACES")
    snap = offset or smooth or follow is not None  # a way between vertices lies under a subdivided surface
    curve = t.out("GeometryNodeSetPosition", {"Geometry": curve, "Position": near if snap else position})

    # 2n equal steps per spline; every odd point is the middle of a stitch
    length = t.out("GeometryNodeSplineLength", name="Length")
    count = t.math("MAXIMUM", t.math("ROUND", t.math("DIVIDE", length, spacing)), 1.0)
    curve = t.store(curve, "ss_p", "FLOAT", t.math("DIVIDE", length, count))
    cyclic = t.out("GeometryNodeInputSplineCyclic")
    points = t.math("ADD", t.math("MULTIPLY", count, 2.0), t.math("SUBTRACT", 1.0, cyclic))
    curve = t.resample(curve, "COUNT", points)

    index = t.out("GeometryNodeSplineParameter", name="Index")
    middle = t.math("GREATER_THAN", t.math("MODULO", index, 2.0), 0.5)
    stitch = t.out("GeometryNodeObjectInfo", {"Object": unit}, "Geometry")
    if material and unit.data.materials:  # a material of the user. It is not put on the stitch mesh, so that nothing can repaint it
        stitch = t.out("GeometryNodeReplaceMaterial",
                       {"Geometry": stitch, "Old": unit.data.materials[0], "New": material})

    def place(points, selection, instance, tangent, made):
        rotation = t.out("FunctionNodeAxesToRotation", {0: tangent, 1: t.named("ss_u", "FLOAT_VECTOR")},
                         primary_axis="X", secondary_axis="Z")
        scale_x = t.math("DIVIDE", t.named("ss_p", "FLOAT"), made) if made else 1.0
        scale = t.out("ShaderNodeCombineXYZ", {"X": scale_x, "Y": 1.0, "Z": 1.0})
        return t.out("GeometryNodeInstanceOnPoints", {"Points": points, "Selection": selection, "Instance": instance,
                                                      "Rotation": rotation, "Scale": scale})

    tangent = t.out("GeometryNodeInputTangent")
    end = t.node("NodeGroupOutput")
    tree.links.new(place(curve, middle, stitch, tangent, stretch), end.inputs[0])
