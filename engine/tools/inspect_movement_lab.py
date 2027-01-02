"""Run only in background Blender on a new session, using a private lab export."""
from pathlib import Path
import sys
import json
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

if not bpy.app.background or bpy.data.filepath:
    raise RuntimeError("Use an empty background Blender session")
folder = Path(sys.argv[sys.argv.index('--')+1]).resolve()
output = folder/'MovementLab.blend'
if output.exists():
    raise FileExistsError(output)
checks = json.loads((folder/'checks.json').read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = checks['fps']
bpy.ops.import_scene.gltf(filepath=str(folder/'MovementLab.glb'))
arm, = [o for o in scene.objects if o.type=='ARMATURE']
arm.animation_data_clear()
arm.animation_data_create()
track = arm.animation_data.nla_tracks.new()
track.name = 'Movement review'
duration = checks['frames_per_action']
scene.frame_start = 0
scene.frame_end = len(checks['tests'])*duration-1
for i,name in enumerate(checks['tests']):
    action = bpy.data.actions[name+'_'+arm.name]
    start = i*duration
    strip = track.strips.new(name,start,action)
    strip.extrapolation = 'NOTHING'
    scene.timeline_markers.new(name,frame=start)
body = scene.objects['MESHY_BODY']
shorts = scene.objects['HGPT_Male_Shorts_Supplied']


def surface(obj,graph):
    active = obj.evaluated_get(graph)
    mesh = active.data
    points = [active.matrix_world@v.co for v in mesh.vertices]
    faces = [list(p.vertices) for p in mesh.polygons]
    return BVHTree.FromPolygons(points,faces,all_triangles=True)


def intersections(frame):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    return set(surface(body,graph).overlap(surface(shorts,graph)))


base = intersections(0)
report = dict(neutral_pairs=len(base),samples=[])
for i,name in enumerate(checks['tests']):
    for offset in (30,60,90):
        frame = i*duration+offset
        pairs = intersections(frame)
        sample = dict(action=name,frame=frame,pairs=len(pairs),new_pairs=len(pairs-base))
        print(sample,flush=True)
        report['samples'].append(sample)
(folder/'garment.json').write_text(json.dumps(report,indent=2))

scene.frame_set(0)
bpy.ops.object.camera_add(location=(3.8655,-3.8955,1.4773))
cam = bpy.context.object
cam.rotation_euler = (Vector((0,-.03,1.09))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.lens = 76
scene.camera = cam
scene.render.resolution_x,scene.render.resolution_y = 800,1000
scene.render.resolution_percentage = 100
for pos,power in [((2,-4,4),360),((-3,-2,3),170),((0,3,3),230)]:
    bpy.ops.object.light_add(type='AREA',location=pos)
    light = bpy.context.object
    light.data.energy,light.data.size = power,3
    light.rotation_euler = (Vector((0,0,1))-light.location).to_track_quat('-Z','Y').to_euler()
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.region_3d.view_perspective='CAMERA'
            area.spaces.active.overlay.show_overlays=False
            area.spaces.active.shading.color_type='TEXTURE'
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(output),compress=True)
