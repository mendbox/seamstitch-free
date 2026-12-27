# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from bpy.props import EnumProperty, StringProperty

from . import sets, upsell

def source_of(obj):
    if obj is None or obj.type != "MESH":
        return None
    return obj.seamstitch.source or obj


class SEAMSTITCH_OT_add(bpy.types.Operator):
    bl_idname = "seamstitch.add"
    bl_label = "Stitch Selected Edges"
    bl_description = "Add live stitches along the selected edges of the active mesh"
    bl_options = {"REGISTER", "UNDO"}

    input: EnumProperty(items=[("SELECTED", "Selected Edges", ""), ("SEAMS", "UV Seams", ""),
                               ("PATTERNFLAT", "PatternFlat Seams", "")], options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, props):
        return {"SELECTED": "Add live stitches along the selected edges of the active mesh",
                "SEAMS": "Add live stitches along the UV seams of the active mesh",
                "PATTERNFLAT": "Stitch the pattern seams. If the mesh has none, PatternFlat suggests them first"
                }[props.input]

    @classmethod
    def poll(cls, context):
        return source_of(context.active_object) is not None

    def execute(self, context):
        if self.input != "SELECTED" and sets.full is None:
            upsell.show("Stitching UV seams")
            self.report({"INFO"}, "Stitching UV seams is in the full SeamStitch")
            return {"CANCELLED"}
        obj = context.active_object
        source = source_of(obj)
        if source != obj:
            if self.input == "SELECTED":
                self.report({"ERROR"}, "Select edges on %s, not on the stitches" % source.name)
                return {"CANCELLED"}
            if sets.lost(source):
                self.report({"ERROR"}, "The model of these stitches is gone")
                return {"CANCELLED"}
            context.view_layer.objects.active = source
        if source.data.library or source.data.override_library or source.library:
            self.report({"ERROR"}, "The mesh is linked from another file. Make it local first")
            return {"CANCELLED"}
        mode, new = context.mode, None
        if mode == "EDIT_MESH":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            if self.input == "PATTERNFLAT":
                error = sets.full.patternflat_suggest(context, source)
                if error:
                    self.report({"ERROR"}, error)
                    return {"CANCELLED"}
            mask = sets.selected_edges(source.data) if self.input == "SELECTED" else sets.full.seam_edges(source.data)
            # a mesh that was never edited has every edge flagged as selected
            untouched = self.input == "SELECTED" and mode == "OBJECT" and mask.all() and len(mask) > 1
            if not mask.any() or untouched:
                self.report({"ERROR"}, "No edges: select edges in Edit Mode" if self.input == "SELECTED"
                            else "The mesh has no UV seams")
                return {"CANCELLED"}
            doubled = sets.same_edges(source, mask)
            new = sets.add(context, source, mask)
        except Exception:
            new = None
            raise
        finally:
            if new is None and mode == "EDIT_MESH" and context.mode == "OBJECT":
                bpy.ops.object.mode_set(mode="EDIT")
        # stay in Object Mode: an edit-mode undo step would not cover the new objects
        for o in context.selected_objects:
            o.select_set(False)
        new.select_set(True)
        context.view_layer.objects.active = new
        if doubled:
            self.report({"WARNING"}, "These edges were already stitched: the new set lies on top of the old one")
        else:
            self.report({"INFO"}, "Stitched %d edges" % int(mask.sum()))
        return {"FINISHED"}


class SetOperator:
    name: StringProperty(options={"HIDDEN"})

    def target(self, context):
        obj = context.scene.objects.get(self.name)
        return obj if obj and obj.seamstitch.source else None


class SEAMSTITCH_OT_update_edges(SetOperator, bpy.types.Operator):
    bl_idname = "seamstitch.update_edges"
    bl_label = "Use Selected Edges"
    bl_description = "Replace the edges of this stitch set with the edges selected on the source mesh"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = self.target(context)
        if obj is None:
            return {"CANCELLED"}
        s = obj.seamstitch
        mode = context.mode
        if mode == "EDIT_MESH":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            mask = sets.selected_edges(s.source.data)
            if not mask.any():
                self.report({"ERROR"}, "No edges are selected on %s" % s.source.name)
                return {"CANCELLED"}
            sets.write_edges(s.source, s.attr, mask)
        finally:
            if mode == "EDIT_MESH":
                bpy.ops.object.mode_set(mode="EDIT")
        return {"FINISHED"}


class SEAMSTITCH_OT_remove(SetOperator, bpy.types.Operator):
    bl_idname = "seamstitch.remove"
    bl_label = "Remove"
    bl_description = "Delete this stitch set"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = self.target(context)
        if obj is None:
            return {"CANCELLED"}
        sets.remove(obj)
        return {"FINISHED"}


class SEAMSTITCH_OT_to_mesh(SetOperator, bpy.types.Operator):
    bl_idname = "seamstitch.to_mesh"
    bl_label = "Make Mesh"
    bl_description = "Make a real mesh copy of these stitches for export"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        obj = self.target(context)
        if obj is None:
            return {"CANCELLED"}
        out = sets.to_mesh(context, obj)
        if out is None:
            self.report({"ERROR"}, "Nothing to copy: the set has no visible stitches")
            return {"CANCELLED"}
        self.report({"INFO"}, "%s: %d faces" % (out.name, len(out.data.polygons)))
        return {"FINISHED"}


classes = (SEAMSTITCH_OT_add, SEAMSTITCH_OT_update_edges, SEAMSTITCH_OT_remove, SEAMSTITCH_OT_to_mesh)
