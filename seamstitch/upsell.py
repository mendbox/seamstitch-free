# SPDX-License-Identifier: GPL-3.0-or-later
"""Locked buttons of the free edition. A click opens a popup with the offer. Nothing pops up by itself and nothing
is sent anywhere."""
import datetime

import bpy
from bpy.props import StringProperty

from . import const


def offer_open(today=None):
    return bool(const.COUPON) and (today or datetime.date.today()) < datetime.date(*const.OFFER_ENDS)


def popup_lines(feature, today=None):
    lines = ["%s: in the full %s." % (feature, const.NAME) if feature else "Get the full %s." % const.NAME]
    if offer_open(today):
        lines.append("50%% off on Superhive through %s." % const.OFFER_LAST_DAY)
        lines.append("Coupon code: %s" % const.COUPON)
    lines.append("After you try the full version, an honest")
    lines.append("review helps us a lot, good or bad.")
    return lines


class SEAMSTITCH_OT_copy_coupon(bpy.types.Operator):
    bl_idname = "seamstitch.copy_coupon"
    bl_label = "Copy Coupon Code"
    bl_description = "Copy the coupon code to the clipboard"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        context.window_manager.clipboard = const.COUPON
        self.report({"INFO"}, "Copied " + const.COUPON)
        return {"FINISHED"}


class SEAMSTITCH_OT_locked(bpy.types.Operator):
    bl_idname = "seamstitch.locked"
    bl_label = "Paid Feature"
    bl_description = "Available in the full version"
    bl_options = {"INTERNAL"}

    feature: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        self.report({"INFO"}, popup_lines(self.feature)[0])
        return context.window_manager.invoke_popup(self, width=400)

    def draw(self, context):
        col = self.layout.column(align=True)
        for line in popup_lines(self.feature):
            if line.startswith("After"):
                col.separator()
            col.label(text=line)
        col.separator()
        if offer_open():
            col.operator("seamstitch.copy_coupon", icon="COPYDOWN")
        col.operator("wm.url_open", text="Get the full " + const.NAME, icon="URL").url = const.STORE_URL

    def execute(self, context):
        self.report({"INFO"}, popup_lines(self.feature)[0])
        return {"CANCELLED"}


def show(feature):
    """The popup needs a window, a script only gets the message."""
    if const.UPSELL:
        bpy.ops.seamstitch.locked("EXEC_DEFAULT" if bpy.app.background else "INVOKE_DEFAULT", feature=feature)


def draw_locked(layout, features):
    if not const.UPSELL:
        return
    box = layout.box()
    box.label(text="Full version", icon="LOCKED")
    col = box.column(align=True)
    for feature in features:  # depress = blue: clickable, but not like the others
        col.operator("seamstitch.locked", text=feature, icon="LOCKED", depress=True).feature = feature
    text = "Full version: 50% off" if offer_open() else "Get the full version"
    box.operator("seamstitch.locked", text=text, icon="URL", depress=True).feature = ""


classes = (SEAMSTITCH_OT_copy_coupon, SEAMSTITCH_OT_locked)
