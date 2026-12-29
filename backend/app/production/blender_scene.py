"""Runs inside Blender: builds the scene described in a JSON file and renders its frames. Not imported by the app."""
import json
import math
import sys
import bpy
from mathutils import Vector

path = sys.argv[sys.argv.index("--") + 1]
with open(path, encoding="utf-8") as fh:
    spec = json.load(fh)


def linear(value):
    parts = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return (*(p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts), 1.0)


bpy.ops.wm.read_factory_settings(use_empty=True)
scene, fps = bpy.context.scene, spec["fps"]
frame_at = lambda t: round(t * fps) + 1
ADD = {"cube": bpy.ops.mesh.primitive_cube_add, "sphere": bpy.ops.mesh.primitive_uv_sphere_add, "cylinder": bpy.ops.mesh.primitive_cylinder_add, "cone": bpy.ops.mesh.primitive_cone_add, "torus": bpy.ops.mesh.primitive_torus_add, "plane": bpy.ops.mesh.primitive_plane_add}


def material(item):
    mat = bpy.data.materials.new(item["id"] or item["kind"])
    mat.use_nodes = True
    node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    values = {"Base Color": linear(item["color"]), "Metallic": item["metallic"], "Roughness": item["roughness"], "Transmission Weight": item["glass"], "Transmission": item["glass"], "Emission Color": linear(item["color"]), "Emission": linear(item["color"]), "Emission Strength": item["glow"]}
    for name, value in values.items():  # some names changed between Blender versions
        if name in node.inputs:
            node.inputs[name].default_value = value
    return mat


for item in spec["objects"]:
    if item["kind"] == "text":
        curve = bpy.data.curves.new(item["id"] or "text", "FONT")
        curve.body, curve.extrude, curve.bevel_depth, curve.align_x, curve.align_y = item["text"], 0.12, 0.015, "CENTER", "CENTER"
        obj = bpy.data.objects.new(curve.name, curve)
        scene.collection.objects.link(obj)
    else:
        ADD[item["kind"]]()
        obj = bpy.context.object
        if item["kind"] in ("sphere", "torus", "cylinder"):
            bpy.ops.object.shade_smooth()
    obj.data.materials.append(material(item))
    turn = lambda v: tuple(math.radians(a) for a in v)
    obj.location, obj.rotation_euler, obj.scale = item["location"], turn(item["rotation"]), item["scale"]
    for key in item["keys"]:
        for name, attribute, convert in (("location", "location", tuple), ("rotation", "rotation_euler", turn), ("scale", "scale", tuple)):
            if key[name] is not None:
                setattr(obj, attribute, convert(key[name]))
                obj.keyframe_insert(attribute, frame=frame_at(key["t"]))

for n, item in enumerate(spec["lights"]):
    lamp = bpy.data.lights.new(f"light-{n}", item["kind"].upper())
    lamp.energy = item["power"] / 200 if item["kind"] == "sun" else item["power"]
    lamp.color = linear(item["color"])[:3]
    if item["kind"] == "area":
        lamp.size = max(0.01, item["size"])
    obj = bpy.data.objects.new(lamp.name, lamp)
    obj.location = item["location"]
    obj.rotation_euler = (Vector(item["target"]) - Vector(item["location"])).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(obj)

camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
target = bpy.data.objects.new("target", None)
scene.collection.objects.link(camera)
scene.collection.objects.link(target)
follow = camera.constraints.new("TRACK_TO")
follow.target, follow.track_axis, follow.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
for key in spec["camera"]:
    camera.location, target.location, camera.data.lens = key["location"], key["target"], key["lens"]
    camera.keyframe_insert("location", frame=frame_at(key["t"]))
    target.keyframe_insert("location", frame=frame_at(key["t"]))
    camera.data.keyframe_insert("lens", frame=frame_at(key["t"]))
scene.camera = camera

world = bpy.data.worlds.new("world")
world.use_nodes = True
back = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
back.inputs[0].default_value, back.inputs[1].default_value = linear(spec["background"]), spec["ambient"]
scene.world = world

for name in ("CYCLES",) if spec["renderer"] == "cycles" else ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"):
    try:  # the fast engine's name depends on the Blender version
        scene.render.engine = name
        break
    except TypeError:
        continue
if scene.render.engine == "CYCLES":
    scene.cycles.samples = spec["samples"]
elif hasattr(scene, "eevee"):
    scene.eevee.taa_render_samples = spec["samples"]
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = spec["width"], spec["pixels_high"], 100
scene.render.fps, scene.frame_start, scene.frame_end = fps, 1, max(1, round(spec["duration"] * fps))
scene.render.image_settings.file_format, scene.render.filepath = "PNG", spec["out"]
try:
    scene.view_settings.view_transform = "Standard"  # keeps brand colours as they were chosen
except TypeError:
    pass
bpy.ops.render.render(animation=True)
