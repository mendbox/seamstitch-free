# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw on Surface and Edit Curve. Session holds the curve and writes the stitch set, the operator turns mouse and
keys into calls of it."""
import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import StringProperty
from bpy_extras import view3d_utils
from mathutils import Vector

from . import curves, sets, surfpath

HEADER = "Drag: draw. Ctrl+click: add point. X: delete. C: close. R: reverse. Enter: done. Esc: cancel"
HANDLES = []  # draw handlers of the running tool, so that they never stay behind


class Session:
    def __init__(self, context, source, obj=None):
        self.source, self.obj, self.new = source, obj, obj is None
        self.rest = surfpath.Surface(source.data)
        self.seen = self.rest  # the pose on screen: the rays hit it
        if curves.follows(source):
            ev = source.evaluated_get(context.evaluated_depsgraph_get())
            me = ev.to_mesh()
            count = len(source.data.vertices)
            if len(me.vertices) >= count:
                self.seen = surfpath.Surface(source.data, surfpath.positions(me)[:count])
            ev.to_mesh_clear()
        self.points, self.closed = [], False
        if obj is not None:
            self.points = [tuple(a) for a in curves.controls(obj)]
            self.closed = obj.seamstitch.closed
        self.before = (list(self.points), self.closed)
        self._shape()

    def ray(self, origin, direction):
        """(anchor, face) of the model under a ray in world space, or None."""
        back = self.source.matrix_world.inverted_safe()
        start = back @ origin
        way = (back.to_3x3() @ direction).normalized()
        return self.seen.ray(start, way)

    def world(self, anchors):
        """Positions on screen (world space) of anchors."""
        if not len(anchors):
            return []
        co, _ = surfpath.evaluate(np.asarray(anchors, float), self.seen.co)
        matrix = self.source.matrix_world
        return [matrix @ Vector(p) for p in co]

    def broken(self):
        """The mesh is in many separate pieces under the curve: it cannot be stitched in one line."""
        return len(self.points) > 1 and (not self.pieces or len(self.pieces) > len(self.points))

    def _shape(self):
        """The way for the preview."""
        controls = np.array(self.points, float).reshape(-1, 6)
        self.pieces = surfpath.path(self.rest, controls, self.closed, curves.step_of(self.source))

    def stroke(self, hits):
        """A drag: a new curve, or more of the one there is."""
        spacing = curves.step_of(self.source) * 4  # the default spacing in the space of the model
        anchors, closed = surfpath.simplify(self.rest, hits, spacing * 0.3, spacing * 8)
        if not len(anchors):
            return
        if not self.points:
            self.closed = closed
        self.points += [tuple(a) for a in anchors]
        self._shape()

    def click(self, hit):
        self.points.append(hit[0])
        self._shape()

    def move(self, index, hit):
        self.points[index] = hit[0]
        self._shape()

    def insert(self, hit):
        """A new control point where it lengthens the curve least: inside it, or at one of its ends."""
        places = self.world(self.points)
        new = self.world([hit[0]])[0]
        n = len(places)
        if n < 2:
            self.points.append(hit[0])
        else:
            costs = []
            for i in range(n if self.closed else n - 1):
                a, b = places[i], places[(i + 1) % n]
                costs.append(((new - a).length + (new - b).length - (a - b).length, i + 1))
            if not self.closed:
                costs += [((new - places[0]).length, 0), ((new - places[-1]).length, n)]
            self.points.insert(min(costs)[1], hit[0])
        self._shape()

    def delete(self, index):
        del self.points[index]
        if len(self.points) < 3:
            self.closed = False
        self._shape()

    def reverse(self):
        self.points.reverse()
        self._shape()

    def toggle_closed(self):
        self.closed = not self.closed and len(self.points) > 2
        self._shape()

    def apply(self, context):
        """Write the curve into the stitch set, which is made with the second point."""
        if len(self.points) < 2:
            if self.obj is not None and self.new:
                sets.remove(self.obj)
                self.obj = None
            return
        if self.obj is None:
            self.obj = curves.add(context, self.source, self.points, self.closed, self.rest)
        else:
            curves.store(self.obj, self.points, self.closed, self.rest)
            sets.rebuild(self.obj)

    def cancel(self):
        if self.obj is None:
            return
        if self.new:
            sets.remove(self.obj)
            self.obj = None
        elif (self.points, self.closed) != self.before:
            curves.store(self.obj, self.before[0], self.before[1], self.rest)
            sets.rebuild(self.obj)


def clear_handles():
    while HANDLES:
        bpy.types.SpaceView3D.draw_handler_remove(HANDLES.pop(), "WINDOW")


@persistent
def on_load(*_args):
    clear_handles()


def _paint(operator):
    import gpu
    from gpu_extras.batch import batch_for_shader
    from gpu_extras.presets import draw_circle_2d

    try:
        session, context = operator.session, bpy.context
        region, view = context.region, context.region_data
        if region != operator.region:
            return

        def screen(points):
            return [view3d_utils.location_3d_to_region_2d(region, view, p) for p in points]

        scale = context.preferences.system.ui_scale
        shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        gpu.state.blend_set("ALPHA")

        def line(points):
            points = [p for p in points if p is not None]
            if len(points) < 2:
                return
            shader.uniform_float("viewportSize", (region.width, region.height))
            shader.uniform_float("lineWidth", 2.0 * scale)
            shader.uniform_float("color", (1.0, 0.6, 0.1, 1.0))
            batch_for_shader(shader, "LINE_STRIP", {"pos": [(p[0], p[1], 0.0) for p in points]}).draw(shader)

        for anchors, closed in session.pieces:
            points = screen(session.world(anchors))
            line(points + points[:1] if closed else points)
        line(operator.trail)
        for i, p in enumerate(screen(session.world(session.points))):
            if p is not None:
                white = i != operator.dragged
                draw_circle_2d(p, (1, 1, 1, 1) if white else (1.0, 0.3, 0.1, 1.0), 5.0 * scale)
                draw_circle_2d(p, (0, 0, 0, 1), 6.5 * scale)
        gpu.state.blend_set("NONE")
    except ReferenceError:  # the operator is gone
        clear_handles()


NAVIGATION = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN",
              "TRACKPADZOOM", "MOUSEROTATE", "MOUSESMARTZOOM", "HOME", "PERIOD", "ACCENT_GRAVE"}


class Tool:
    """The modal part, shared by the two operators."""
    bl_options = {"REGISTER", "UNDO"}

    def start(self, context, source, obj):
        area = context.area
        if area is None or area.type != "VIEW_3D":
            self.report({"ERROR"}, "Use this in the 3D View")
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        if area.spaces.active.region_quadviews:
            self.report({"ERROR"}, "Leave Quad View first (View menu, Area, Toggle Quad View)")
            return {"CANCELLED"}
        self.area = area
        self.region = next(r for r in area.regions if r.type == "WINDOW")
        self.view = area.spaces.active.region_3d
        self.session = Session(context, source, obj)
        self.trail, self.hits, self.dragged, self.drawing, self.moved = [], [], -1, False, False
        clear_handles()
        HANDLES.append(bpy.types.SpaceView3D.draw_handler_add(_paint, (self,), "WINDOW", "POST_PIXEL"))
        area.header_text_set(HEADER)
        context.workspace.status_text_set(HEADER)
        context.window_manager.modal_handler_add(self)
        area.tag_redraw()
        return {"RUNNING_MODAL"}

    def finish(self, context, result):
        clear_handles()
        self.area.header_text_set(None)
        context.workspace.status_text_set(None)
        self.area.tag_redraw()
        return result

    def cancel(self, context):  # Blender ends the tool itself, for example when another file is opened
        clear_handles()

    def mouse(self, event):
        """Position in the window region, None over another region that lies on it or outside."""
        x, y = event.mouse_x, event.mouse_y
        for r in self.area.regions:
            if r.type != "WINDOW" and r.width > 1 and r.height > 1 \
                    and r.x <= x < r.x + r.width and r.y <= y < r.y + r.height:
                return None
        r = self.region
        if not (r.x <= x < r.x + r.width and r.y <= y < r.y + r.height):
            return None
        return Vector((x - r.x, y - r.y))

    def hit(self, spot):
        origin = view3d_utils.region_2d_to_origin_3d(self.region, self.view, spot)
        direction = view3d_utils.region_2d_to_vector_3d(self.region, self.view, spot)
        if not self.view.is_perspective:  # an orthographic ray starts just outside the model: far away it gets coarse
            source = self.session.source
            radius = source.dimensions.length
            centre = source.matrix_world @ (sum((Vector(c) for c in source.bound_box), Vector()) / 8)
            origin = origin + direction * ((centre - origin).dot(direction) - 2 * radius - 1e-3)
        return self.session.ray(origin, direction)

    def under(self, context, spot):
        """The control point under the mouse, or -1."""
        best, found = 12.0 * context.preferences.system.ui_scale, -1
        for i, p in enumerate(self.session.world(self.session.points)):
            q = view3d_utils.location_3d_to_region_2d(self.region, self.view, p)
            if q is not None and (q - spot).length <= best:
                best, found = (q - spot).length, i
        return found

    def modal(self, context, event):
        try:
            return self.handle(context, event)
        except Exception:
            self.finish(context, None)
            raise

    def handle(self, context, event):
        session, kind = self.session, event.type
        if kind.startswith("WHEEL") and (event.ctrl or event.alt or self.mouse(event) is None):
            return {"RUNNING_MODAL"}  # it would change the frame, the mode or the workspace under the tool
        if kind in NAVIGATION or kind.startswith(("NDOF", "NUMPAD_")) and kind != "NUMPAD_ENTER" \
                or kind == "LEFTMOUSE" and event.alt:
            return {"PASS_THROUGH"}
        self.area.tag_redraw()
        spot = self.mouse(event)
        if kind == "LEFTMOUSE" and event.value in {"PRESS", "DOUBLE_CLICK"} and spot is not None:
            index = self.under(context, spot)
            if index >= 0:
                self.dragged, self.moved = index, False
            else:
                hit = self.hit(spot)
                if event.ctrl or event.oskey:
                    if hit:
                        session.insert(hit)
                        self.apply(context)
                else:
                    self.drawing, self.trail, self.hits = True, [spot], [hit] if hit else []
        elif kind == "MOUSEMOVE" and spot is not None:
            if self.dragged >= 0:
                hit = self.hit(spot)
                if hit:
                    session.move(self.dragged, hit)
                    self.moved = True
            elif self.drawing:
                last = self.trail[-1]
                count = max(int((spot - last).length / 4.0), 1)
                for i in range(1, count + 1):
                    hit = self.hit(last.lerp(spot, i / count))
                    if hit:
                        self.hits.append(hit)
                self.trail.append(spot)
        elif kind == "LEFTMOUSE" and event.value == "RELEASE":
            if self.dragged >= 0:
                self.dragged = -1
                if self.moved:
                    self.apply(context)
            elif self.drawing:
                self.drawing = False
                short = sum((b - a).length for a, b in zip(self.trail, self.trail[1:])) < 6.0
                if self.hits:
                    session.click(self.hits[0]) if short else session.stroke(self.hits)
                    self.apply(context)
                else:
                    self.report({"INFO"}, "Draw on %s" % session.source.name)
                self.trail, self.hits = [], []
        elif event.value == "PRESS" and not self.drawing and self.dragged < 0:
            if kind in {"X", "DEL"} and spot is not None:
                index = self.under(context, spot)
                if index >= 0:
                    session.delete(index)
                    self.apply(context)
            elif kind == "C":
                session.toggle_closed()
                self.apply(context)
            elif kind == "R":
                session.reverse()
                self.apply(context)
            elif kind in {"RET", "NUMPAD_ENTER"}:
                return self.done(context)
            elif kind == "ESC":
                session.cancel()
                return self.finish(context, {"CANCELLED"})
        return {"RUNNING_MODAL"}

    def apply(self, context):
        self.session.apply(context)
        if self.session.broken():
            self.report({"WARNING"}, "%s is in separate pieces here: use Merge by Distance on it first"
                        % self.session.source.name)

    def done(self, context):
        obj = self.session.obj
        if len(self.session.points) == 1:
            self.report({"WARNING"}, "A curve needs two points: add one, or press Esc")
            return {"RUNNING_MODAL"}
        if obj is None:
            self.report({"INFO"}, "No curve drawn")
            return self.finish(context, {"CANCELLED"})
        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return self.finish(context, {"FINISHED"})


class SEAMSTITCH_OT_draw(Tool, bpy.types.Operator):
    bl_idname = "seamstitch.draw"
    bl_label = "Draw on Surface"
    bl_description = "Draw a curve on the model and stitch along it. It may cross the edges at any angle"

    def invoke(self, context, event):
        from .ops import linked, source_of
        source = source_of(context.active_object)
        if source is None or sets.lost(source):
            self.report({"ERROR"}, "Select a mesh")
            return {"CANCELLED"}
        if linked(source):
            self.report({"ERROR"}, "The mesh is linked from another file. Make it local first")
            return {"CANCELLED"}
        if not len(source.data.polygons):
            self.report({"ERROR"}, "%s has no faces to draw on" % source.name)
            return {"CANCELLED"}
        return self.start(context, source, None)


class SEAMSTITCH_OT_edit_curve(Tool, bpy.types.Operator):
    bl_idname = "seamstitch.edit_curve"
    bl_label = "Edit Curve"
    bl_description = "Drag the points of the curve, add and delete points"

    name: StringProperty(options={"HIDDEN"})

    def invoke(self, context, event):
        obj = context.scene.objects.get(self.name)
        from .ops import curve_problem
        if obj is None or not obj.seamstitch.surface or sets.modifier(obj) is None:
            return {"CANCELLED"}
        error = curve_problem(obj) or (None if curves.valid(obj) else "The mesh was edited: press Re-project first")
        if error:
            self.report({"ERROR"}, error)
            return {"CANCELLED"}
        return self.start(context, obj.seamstitch.surface, obj)


classes = (SEAMSTITCH_OT_draw, SEAMSTITCH_OT_edit_curve)
