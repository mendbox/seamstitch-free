# SPDX-License-Identifier: GPL-3.0-or-later
import bpy

from . import const, feedback, ops, sets, upsell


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
        if sets.full:
            col.operator("seamstitch.add", text="Stitch UV Seams", icon="UV_EDGESEL").input = "SEAMS"
            col.operator("seamstitch.add", text="Stitch PatternFlat Seams", icon="MOD_UVPROJECT").input = "PATTERNFLAT"
        stitch_sets = [obj] if obj != source else sets.of_source(source)
        for item in stitch_sets:
            self.draw_set(layout.box(), item)
        if not sets.full:
            upsell.draw_locked(layout, ("Stitch UV Seams", "Stitch PatternFlat Seams",
                                        "Double, Cross, Whip, Blanket"))

    def draw_set(self, box, item):
        s = item.seamstitch
        head = box.row()
        # in Edit Mode the attribute lives in the edit mesh and cannot be counted cheaply
        edges = "" if s.source.mode == "EDIT" else ": %d edges" % sets.edge_count(s.source, s.attr)
        head.label(text=item.name + edges, icon="CURVE_PATH")
        head.operator("seamstitch.remove", text="", icon="X").name = item.name
        if sets.lost(s.source):
            box.label(text="Its model was deleted", icon="ERROR")
            return
        if sets.modifier(item) is None:
            box.label(text="Converted: no longer live", icon="INFO")
            return
        box.prop(s, "kind")
        col = box.column(align=True)
        col.prop(s, "spacing")
        row = col.row()
        row.active = s.kind not in const.CONTINUOUS
        row.prop(s, "length")
        row = col.row()
        row.active = s.kind != "STRAIGHT"
        row.prop(s, "width")
        col.prop(s, "thread")
        col.prop(s, "offset")
        col.prop(s, "smoothing")
        box.prop(s, "color")
        row = box.row(align=True)
        row.operator("seamstitch.update_edges", text="Update Edges", icon="FILE_REFRESH").name = item.name
        row.operator("seamstitch.to_mesh", icon="MESH_DATA").name = item.name


classes = (SEAMSTITCH_PT_panel,)
