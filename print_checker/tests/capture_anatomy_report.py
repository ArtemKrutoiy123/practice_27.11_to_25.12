"""Capture Print Checker in the actual anatomy scene without saving that scene."""
import hashlib
import sys
import json
import math
from pathlib import Path
import traceback
import bpy
from mathutils import Vector, Euler

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'tests' / 'output' / 'anatomy_interface'
OUTPUT.mkdir(parents=True, exist_ok=True)
SOURCE = Path(bpy.data.filepath)
SOURCE_HASH = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / 'printers.json'
Path(addon.presets.preset_path()).write_text('{}', encoding='utf-8')
addon.register()
scene = bpy.context.scene
settings = scene.printcheck
heart = bpy.data.objects.get('New_Heart')
if heart is None:
    raise RuntimeError('New_Heart was not found in the source scene')
bpy.context.preferences.view.smooth_view = 0
area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
area.spaces.active.show_region_ui = True
area.spaces.active.shading.type = 'SOLID'
area.spaces.active.shading.color_type = 'MATERIAL'
area.spaces.active.overlay.show_floor = False
area.spaces.active.overlay.show_extras = False
region = next(r for r in area.regions if r.type == 'WINDOW')
summary = {'source': str(SOURCE), 'source_sha256_before': SOURCE_HASH,
           'blender': bpy.app.version_string, 'scene_scale_length': scene.unit_settings.scale_length,
           'scene_unit_system': scene.unit_settings.system, 'captures': []}
step = 0

def frame(objects):
    points = [obj.matrix_world @ Vector(c) for obj in objects for c in obj.bound_box]
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    rv = area.spaces.active.region_3d
    rv.view_perspective = 'PERSP'
    rv.view_rotation = Euler((math.radians(76), 0, math.radians(25)), 'XYZ').to_quaternion()
    rv.view_location = (low + high) * 0.5
    rv.view_distance = max(high - low) * 1.8
    area.spaces.active.clip_end = max(1000, rv.view_distance * 10)

def record():
    item = settings.results[0]
    return {'status': item.status, 'message': item.message,
            'vertices': len(heart.data.vertices), 'faces': len(heart.data.polygons),
            'parts': item.part_count, 'dimensions_mm': list(item.dimensions)}

def capture(name):
    bpy.ops.screen.screenshot(filepath=str(OUTPUT / (name + '.png')))
    summary['captures'].append(name + '.png')
    print('ANATOMY_CAPTURE ' + name, flush=True)

visible = [o for o in scene.objects if o.type == 'MESH' and o.visible_get()]
frame(visible or [heart])

def advance():
    global step
    try:
        next(r for r in area.regions if r.type == 'UI').active_panel_category = '3D-печать'
        with bpy.context.temp_override(area=area, region=region):
            if step == 0:
                bpy.context.window.event_simulate(type='ESC', value='PRESS')
                bpy.context.window.event_simulate(type='ESC', value='RELEASE')
            elif step == 1:
                capture('00_anatomy_scene')
                for obj in scene.objects:
                    if obj.type == 'MESH':
                        obj.hide_set(obj != heart)
                heart.hide_set(False)
                addon.operators.activate_object(bpy.context, heart)
                frame([heart])
                addon.results.refresh_results(bpy.context, [heart])
                summary['before'] = record()
                print('ANATOMY_BEFORE ' + json.dumps(summary['before'], ensure_ascii=False), flush=True)
            elif step == 2:
                capture('01_heart_check')
                bpy.ops.printcheck.show_issue(kind='TINY')
            elif step == 3:
                capture('02_heart_defects')
                if heart.mode != 'OBJECT':
                    bpy.ops.object.mode_set(mode='OBJECT')
                frame([heart])
                settings.show_merge_options = True
            elif step == 4:
                capture('03_heart_repair_options')
                bpy.ops.printcheck.merge_vertices()
                summary['after'] = record()
                print('ANATOMY_AFTER ' + json.dumps(summary['after'], ensure_ascii=False), flush=True)
            elif step == 5:
                capture('04_heart_passed')
                heart.location.x += 0.1
                bpy.context.view_layer.update()
            elif step == 6:
                capture('05_heart_changed')
                summary['source_sha256_after'] = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
                summary['source_unchanged'] = summary['source_sha256_after'] == SOURCE_HASH
                (OUTPUT / 'anatomy_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
                assert summary['source_unchanged']
                bpy.ops.wm.quit_blender()
                return None
        for a in bpy.context.screen.areas:
            a.tag_redraw()
        step += 1
        return 1.2
    except Exception:
        traceback.print_exc()
        (OUTPUT / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        bpy.ops.wm.quit_blender()
        return None

bpy.app.timers.register(advance, first_interval=1.5)
