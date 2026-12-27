# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty

from . import const, sets, upsell


def _changed(self, context):
    if self.ready:
        sets.rebuild(self.id_data)


def _kind_changed(self, context):
    if not self.ready:
        return
    if sets.paid(self.kind) and sets.full is None:  # go back and say why
        name = dict((i, n) for i, n, _ in const.TYPES)[self.kind]
        self.ready = False
        self.kind = self.last_kind
        self.ready = True
        upsell.show(name)
        return
    self.last_kind = self.kind
    sets.rebuild(self.id_data)


# Sizes are millimetres in plain number fields: Blender drags a length field by 1 cm per pixel, too coarse here.
def _size(name, description, default):
    return FloatProperty(name=name + " (mm)", description=description, default=default, min=0.01,
                         soft_max=1000.0, step=10, precision=2, update=_changed)


class SeamStitchSettings(bpy.types.PropertyGroup):
    source: PointerProperty(type=bpy.types.Object)
    unit: PointerProperty(type=bpy.types.Object)
    attr: StringProperty()
    ready: BoolProperty(default=False)  # false while a new set is filled in, so it is built once
    last_kind: StringProperty(default="STRAIGHT")
    kind: EnumProperty(name="Type", update=_kind_changed,
                       # every build lists every type: a file made with the full version must open anywhere
                       items=[(i, n if sets.full or not paid else n + " (Full)", "", k)
                              for k, (i, n, paid) in enumerate(const.TYPES)])
    spacing: _size("Spacing", "Distance between stitches along the seam", 10.0)
    length: _size("Length", "Length of one stitch. Kept below the spacing", 7.5)
    width: _size("Width", "Size across the seam (zigzag, cross, double row, whipstitch, blanket)", 6.0)
    thread: _size("Thread", "Thread diameter", 3.2)
    offset: FloatProperty(name="Offset (mm)", description="Distance from the seam. Negative is the other side",
                          default=0.0, soft_min=-100.0, soft_max=100.0, step=10, precision=2, update=_changed)
    smoothing: IntProperty(name="Smoothing", description="Straighten a jagged seam. 0 follows the edges exactly",
                           default=4, min=0, max=30, update=_changed)
    color: FloatVectorProperty(name="Color", subtype="COLOR", size=3, min=0.0, max=1.0,
                               default=(0.75, 0.55, 0.2), update=_changed)
