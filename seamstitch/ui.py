# SPDX-License-Identifier: GPL-3.0-or-later
import bpy

from . import const, curves, feedback, ops, sets, upsell


def draw_buttons(box, item, curve):
    row = box.row(align=True)
    if curve:
        row.operator("seamstitch.edit_curve", icon="GREASEPENCIL").name = item.name
        row.operator("seamstitch.reverse", text="", icon="ARROW_LEFTRIGHT").name = item.name
        row.operator("seamstitch.reproject", text="", icon="MOD_SHRINKWRAP").name = item.name
        row = box.row(align=True)
    else:
        row.operator("seamstitch.update_edges", text="Update Edges", icon="FILE_REFRESH").name = item.name
    row.operator("seamstitch.to_mesh", icon="MESH_DATA").name = item.name


class SEAMSTITCH_PT_panel(bpy.types.Panel):
    bl_label = "SeamStitch"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SeamStitch"

    @feedback.below
    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        source = ops.source_of(obj)
        if source is None:
            layout.label(text="Select a mesh")
            return
        col = layout.column(align=True)
        col.operator("seamstitch.add", icon="EDGESEL").input = "SELECTED"
        col.operator("seamstitch.draw", icon="GREASEPENCIL")
        stitch_sets = [obj] if obj != source else sets.of_source(source)
        for item in stitch_sets:
            self.draw_set(layout.box(), item)
        upsell.draw_locked(layout, ("Stitch UV Seams", "Stitch PatternFlat Seams", "Sharp Edges, Open Borders",
                                        "10 more stitch types", "Ready styles", "Custom objects"))

    def draw_set(self, box, item):
        s = item.seamstitch
        source = sets.host(item)
        curve = s.surface is not None
        head = box.row()
        # in Edit Mode the attribute lives in the edit mesh and cannot be counted cheaply
        if curve:
            edges = ": drawn curve"
        else:
            edges = "" if source.mode == "EDIT" else ": %d edges" % sets.edge_count(source, s.attr)
        head.label(text=item.name + edges, icon="CURVE_PATH")
        head.operator("seamstitch.remove", text="", icon="X").name = item.name
        if sets.lost(source):
            box.label(text="Its model was deleted", icon="ERROR")
            return
        if sets.modifier(item) is None:
            box.label(text="Converted: no longer live", icon="INFO")
            return
        if curve and source.mode != "EDIT":
            if not curves.valid(item):
                box.label(text="The mesh was edited: press Re-project", icon="ERROR")
            elif not curves.follows(source):
                box.label(text="Curve cannot follow this modifier", icon="ERROR")
        if s.shape == "CUSTOM":
            box.label(text="Custom object: fixed in this edition", icon="INFO")
            draw_buttons(box, item, curve)
            return
        box.prop(s, "kind")
        if s.note:
            box.label(text=s.note, icon="INFO")
        if sets.frozen(s):
            box.label(text="This set is fixed in this edition", icon="INFO")
            draw_buttons(box, item, curve)
            return
        # Lite keeps the stitch mesh of a paid type as it is: what only shapes that mesh cannot work
        fixed = sets.paid(s.kind)
        if fixed:
            box.label(text="This type keeps its shape here", icon="INFO")
        col = box.column(align=True)
        col.prop(s, "spacing")
        if s.capped:
            col.label(text="In use: %.2f mm (%d stitches at most)" % (s.capped, const.MAX_STITCHES), icon="ERROR")
        shape = col.column(align=True)
        shape.enabled = not fixed
        row = shape.row()
        row.active = s.kind not in const.CONTINUOUS  # wrapped types use it on inner seams
        row.prop(s, "length")
        row = shape.row()
        row.active = s.kind != "STRAIGHT"
        row.prop(s, "width")
        shape.prop(s, "thread")
        col.prop(s, "offset")
        col.prop(s, "smoothing")
        col = box.column(align=True)
        col.enabled = not fixed
        col.prop(s, "height")
        col.prop(s, "sink")
        col.prop(s, "segments")
        col = box.column(align=True)
        col.prop(s, "material")
        if s.material is None:
            col.prop(s, "color")
            col.prop(s, "roughness")
        draw_buttons(box, item, curve)


classes = (SEAMSTITCH_PT_panel,)
