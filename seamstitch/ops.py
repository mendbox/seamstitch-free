# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from bpy.props import EnumProperty, StringProperty

from . import sets, upsell

EVERY_EDGE = "Every edge is selected. To stitch them all, press Tab and press the button in Edit Mode"


def _untouched(mask):
    """A mesh that was never edited (a new or imported one) has every edge flagged as selected."""
    return mask.all() and len(mask) > 1


def linked(source):
    return bool(source.data.library or source.data.override_library or source.library)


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
                               ("PATTERNFLAT", "PatternFlat Seams", ""), ("SHARP", "Sharp Edges", ""),
                               ("BORDERS", "Open Borders", "")], options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, props):
        return {"SELECTED": "Add live stitches along the selected edges of the active mesh",
                "SEAMS": "Add live stitches along the UV seams of the active mesh",
                "PATTERNFLAT": "Stitch the pattern seams. If the mesh has none, PatternFlat suggests them first",
                "SHARP": "Add live stitches along the edges marked sharp",
                "BORDERS": "Add live stitches along hems and openings: edges with one face. Set Offset to move them in"
                }[props.input]

    @classmethod
    def poll(cls, context):
        return source_of(context.active_object) is not None

    def execute(self, context):
        if self.input != "SELECTED" and sets.full is None:
            name = {"SHARP": "Stitching sharp edges", "BORDERS": "Stitching open borders"}.get(self.input,
                                                                                             "Stitching UV seams")
            upsell.show(name)
            self.report({"INFO"}, "%s is in the full SeamStitch" % name)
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
        if linked(source):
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
            if self.input == "SELECTED":
                mask = sets.selected_edges(source.data)
                if mode == "OBJECT" and _untouched(mask):
                    self.report({"ERROR"}, EVERY_EDGE)
                    return {"CANCELLED"}
                empty = "No edges: select edges in Edit Mode"
            else:
                find, empty = {"SHARP": ("sharp_edges", "The mesh has no edges marked sharp (Edge menu, Mark Sharp)"),
                               "BORDERS": ("border_edges", "The mesh has no open borders")}.get(
                    self.input, ("seam_edges", "The mesh has no UV seams"))
                mask = getattr(sets.full, find)(source.data)
            if not mask.any():
                self.report({"ERROR"}, empty)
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
        if sets.lost(s.source):
            self.report({"ERROR"}, "The model of these stitches is gone")
            return {"CANCELLED"}
        if linked(s.source):
            self.report({"ERROR"}, "The mesh is linked from another file. Make it local first")
            return {"CANCELLED"}
        mode, back = context.mode, True
        editing = s.source.data.is_editmode  # Edit Mode of another object says nothing about this selection
        if mode == "EDIT_MESH":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            mask = sets.selected_edges(s.source.data)
            if not mask.any() or (not editing and _untouched(mask)):
                self.report({"ERROR"}, "No edges are selected on %s" % s.source.name if not mask.any() else
                            "Every edge of %s is selected. To stitch them all, select it, press Tab and press the "
                            "button in Edit Mode" % s.source.name)
                return {"CANCELLED"}
            if sets.sharing(obj):  # a copy gets edges of its own, the other set keeps the old ones
                s.attr = sets.new_attr()
                back = False  # an edit-mode undo step would not cover the change of the stitches
            sets.write_edges(s.source, s.attr, mask)
            sets.rebuild(obj)
        finally:
            if mode == "EDIT_MESH" and back:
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


class SEAMSTITCH_OT_style(SetOperator, bpy.types.Operator):
    bl_idname = "seamstitch.style"
    bl_label = "Apply Style"
    bl_description = "Set type, sizes and color of this set to a ready style"
    bl_options = {"REGISTER", "UNDO"}

    style: EnumProperty(name="Style", items=[(k, v[0], "") for k, v in sets.full.STYLES.items()] if sets.full
                        else [("NONE", "None", "")])

    def execute(self, context):
        obj = self.target(context)
        if obj is None or not sets.apply_style(obj, self.style):
            return {"CANCELLED"}
        return {"FINISHED"}


classes = (SEAMSTITCH_OT_add, SEAMSTITCH_OT_update_edges, SEAMSTITCH_OT_remove, SEAMSTITCH_OT_to_mesh)
if sets.full:
    classes += (SEAMSTITCH_OT_style,)
