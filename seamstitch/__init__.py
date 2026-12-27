# SPDX-License-Identifier: GPL-3.0-or-later
"""SeamStitch: live stitches along edges and UV seams. Mendbox Studio."""
try:
    import bpy
except ImportError:  # shapes.py is also tested under system Python
    bpy = None

if bpy is not None:
    from . import ops, props, sets, ui, upsell

    classes = (props.SeamStitchSettings,) + upsell.classes + ops.classes + ui.classes

    def register():
        if hasattr(bpy.types, "SEAMSTITCH_PT_panel"):
            raise RuntimeError("SeamStitch and SeamStitch Lite cannot both be enabled. Disable one of them")
        for c in classes:
            bpy.utils.register_class(c)
        bpy.types.Object.seamstitch = bpy.props.PointerProperty(type=props.SeamStitchSettings)
        for handlers in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.load_post):
            handlers.append(sets.refresh_copies)

    def unregister():
        for handlers in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.load_post):
            if sets.refresh_copies in handlers:
                handlers.remove(sets.refresh_copies)
        del bpy.types.Object.seamstitch
        for c in reversed(classes):
            bpy.utils.unregister_class(c)
