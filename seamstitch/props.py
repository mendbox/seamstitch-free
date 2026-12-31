# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty

from . import const, sets, upsell


def _changed(self, context):
    if self.ready:
        sets.rebuild(self.id_data)


def _color_changed(self, context):
    if self.ready and sets.rebuild(self.id_data):  # rebuild first: a copy gets its own material
        mat = sets.thread_material(self.id_data)
        if mat:
            sets.paint(mat, color=tuple(self.color))


def _roughness_changed(self, context):
    if self.ready and sets.rebuild(self.id_data):
        mat = sets.thread_material(self.id_data)
        if mat:
            sets.paint(mat, roughness=self.roughness)


def _kind_changed(self, context):
    if not self.ready:
        return
    if sets.paid(self.kind):  # go back and say why
        name = dict((i, n) for i, n, _ in const.TYPES)[self.kind]
        self.note = "%s is not part of %s" % (name, const.FREE_NAME)
        self.ready = False
        self.kind = self.last_kind
        self.ready = True
        upsell.show(name)
        return
    self.last_kind = self.kind
    self.note = ""
    sets.rebuild(self.id_data)


# Sizes are millimetres in plain number fields: Blender drags a length field by 1 cm per pixel, too coarse here.
def _size(name, description, default):
    return FloatProperty(name=name + " (mm)", description=description, default=default, min=0.01,
                         soft_max=1000.0, step=10, precision=2, update=_changed)


def _object(name, description):
    return PointerProperty(type=bpy.types.Object, name=name, description=description, update=_changed)


def _axis(name, description, default):
    return EnumProperty(name=name, description=description, default=default, update=_changed,
                        items=[(a, a, "") for a in ("X", "Y", "Z", "-X", "-Y", "-Z")])


class SeamStitchSettings(bpy.types.PropertyGroup):
    source: PointerProperty(type=bpy.types.Object)
    unit: PointerProperty(type=bpy.types.Object)
    surface: PointerProperty(type=bpy.types.Object)  # the model of a set on a drawn curve (curves.py)
    closed: BoolProperty()
    follows: BoolProperty()  # the tree of a curve set follows the pose
    topology: StringProperty()
    attr: StringProperty()
    ready: BoolProperty(default=False)  # false while a new set is filled in, so it is built once
    last_kind: StringProperty(default="STRAIGHT")
    kind: EnumProperty(name="Type", update=_kind_changed,
                       # every build lists every type: a file made with the full version must open anywhere
                       items=[(i, n + " (Full)" if paid else n, "", k)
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
                               default=(0.75, 0.55, 0.2), update=_color_changed)
    roughness: FloatProperty(name="Roughness", description="Roughness of the thread material", subtype="FACTOR",
                             default=0.6, min=0.0, max=1.0, update=_roughness_changed)
    material: PointerProperty(type=bpy.types.Material, name="Material", update=_changed,
                              description="Your own material for the thread. Empty: the material of the set")
    # the defaults of the next three give the stitches of version 0.1
    height: FloatProperty(name="Height", description="Height of the arch of a stitch. 0 is flat",
                          default=1.0, min=0.0, soft_max=4.0, step=10, precision=2, update=_changed)
    sink: FloatProperty(name="Sink (mm)", description="Depth of the two ends of a stitch under the surface",
                        default=0.0, min=0.0, soft_max=20.0, step=10, precision=2, update=_changed)
    segments: IntProperty(name="Thread Sides", description="Faces around the thread. Fewer makes a lighter scene",
                          default=6, min=3, max=12, update=_changed)
    wrap: BoolProperty(name="Wrap Edge", default=False, update=_changed,
                       description="Take the thread round cut edges (edges with one face) to the back of the fabric")
    fabric: FloatProperty(name="Fabric Thickness (mm)", default=0.0, min=0.0, soft_max=20.0, step=10, precision=2,
                          update=_changed, description="Thickness of the fabric the thread goes round. A Solidify "
                          "modifier at the end of the stack of the model is read instead")
    solid: FloatProperty(default=-1.0)  # thickness read from Solidify, in Blender units; -1: none
    made: FloatProperty()  # the spacing the stitch mesh was made for, in Blender units
    capped: FloatProperty()  # the spacing in use (mm) when it had to be raised, else 0
    note: StringProperty()
    shape: EnumProperty(name="Shape", update=_changed,
                        items=[("STITCH", "Stitch", "Thread stitches"),
                               ("CUSTOM", "Custom Object", "Repeat an object of yours along the line")])
    custom: _object("Object", "The object to repeat: a zipper tooth, a rivet, a stud")
    custom_start: _object("Start", "One object at the start of an open line, for example a zipper slider")
    custom_end: _object("End", "One object at the end of an open line, for example a zipper stop")
    custom_forward: _axis("Forward", "The axis of the object that runs along the line", "X")
    custom_up: _axis("Up", "The axis of the object that points out of the surface", "Z")
    custom_scale: FloatProperty(name="Scale", description="1: one object is as long as the spacing", default=1.0,
                                min=0.001, soft_max=4.0, step=5, precision=3, update=_changed)
    custom_stretch: BoolProperty(name="Stretch to Spacing", default=True, update=_changed,
                                 description="Fit a whole number of objects to the length of the line")
    custom_rotate: FloatProperty(name="Rotate", subtype="ANGLE", default=0.0, update=_changed,
                                 description="Turn every object around the normal of the surface")
    custom_lift: FloatProperty(name="Lift (mm)", description="Distance from the surface. Negative sinks in",
                               default=0.0, soft_min=-100.0, soft_max=100.0, step=10, precision=2, update=_changed)
    signature: StringProperty()
