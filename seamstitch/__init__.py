# SPDX-License-Identifier: GPL-3.0-or-later
"""SeamStitch: live stitches along edges and UV seams. Mendbox Studio."""
try:
    import bpy
except ImportError:  # shapes.py is also tested under system Python
    bpy = None

if bpy is not None:
    from . import draw, ops, props, sets, ui, upsell

    classes = (props.SeamStitchSettings,) + upsell.classes + ops.classes + draw.classes + ui.classes

    def register():
        if hasattr(bpy.types, "SEAMSTITCH_PT_panel"):
            raise RuntimeError("SeamStitch and SeamStitch Lite cannot both be enabled. Disable one of them")
        for c in classes:
            bpy.utils.register_class(c)
        bpy.types.Object.seamstitch = bpy.props.PointerProperty(type=props.SeamStitchSettings)
        for handlers in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.load_post):
            handlers.append(sets.refresh_copies)
        bpy.app.handlers.load_pre.append(draw.on_load)
        for handlers in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
            handlers.append(sets.forget_meshes)
        bpy.app.handlers.load_post.append(sets.load_curves)

    def unregister():
        draw.clear_handles()
        if draw.on_load in bpy.app.handlers.load_pre:
            bpy.app.handlers.load_pre.remove(draw.on_load)
        for handlers in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
            if sets.forget_meshes in handlers:
                handlers.remove(sets.forget_meshes)
        if sets.load_curves in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.remove(sets.load_curves)
        for handlers in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.load_post):
            if sets.refresh_copies in handlers:
                handlers.remove(sets.refresh_copies)
        del bpy.types.Object.seamstitch
        for c in reversed(classes):
            bpy.utils.unregister_class(c)
