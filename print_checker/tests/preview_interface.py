"""Снимки настоящего интерфейса: запускать отдельным оконным Blender с --factory-startup.
Профиль для этой проверки должен быть изолирован от рабочих настроек.
"""
import sys
from pathlib import Path
import traceback

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output" / "interface"
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / "printers.json"
Path(addon.presets.preset_path()).write_text("{}", encoding="utf-8")
addon.register()
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
bpy.context.preferences.view.smooth_view = 0
bpy.ops.mesh.primitive_cube_add(size=40)
obj = bpy.context.object
obj.name = "Учебная деталь"
obj.color = (0.18, 0.46, 0.72, 1)
area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
area.spaces.active.show_region_ui = True
area.spaces.active.shading.color_type = "OBJECT"
area.spaces.active.overlay.show_floor = False
area.spaces.active.region_3d.view_distance = 120
area.spaces.active.region_3d.view_location = (0, 0, 0)
region = next(r for r in area.regions if r.type == "WINDOW")
step = 0


def snapshot(name):
    bpy.ops.screen.screenshot(filepath=str(OUTPUT / (name + ".png")))
    print("PRINTCHECK_UI_CAPTURE " + name, flush=True)


def advance():
    global step, good, normal, small, parts_object
    try:
        ui = next(r for r in area.regions if r.type == "UI")
        ui.active_panel_category = "3D-печать"
        with bpy.context.temp_override(area=area, region=region):
            if step == 0:
                bpy.context.window.event_simulate(type="ESC", value="PRESS")
                bpy.context.window.event_simulate(type="ESC", value="RELEASE")
            elif step == 1:
                snapshot("01_ready")
                bm = bmesh.new()
                bm.from_mesh(obj.data)
                bm.faces.ensure_lookup_table()
                bmesh.ops.delete(bm, geom=[max(bm.faces, key=lambda f: f.calc_center_median().z)], context="FACES_ONLY")
                bm.to_mesh(obj.data)
                bm.free()
                obj.data.update()
                addon.results.refresh_results(bpy.context, [obj])
            elif step == 2:
                snapshot("02_problem")
                bpy.ops.printcheck.show_issue(kind="BOUNDARY")
            elif step == 3:
                snapshot("03_highlight")
                bpy.ops.object.mode_set(mode="OBJECT")
                obj.location.x += 1
                bpy.context.view_layer.update()
            elif step == 4:
                snapshot("04_changed")
                bpy.data.objects.remove(obj, do_unlink=True)
                bpy.ops.mesh.primitive_cube_add(size=40)
                good = bpy.context.object
                good.name = "Исправленная деталь"
                good.color = (0.18, 0.46, 0.72, 1)
                addon.results.refresh_results(bpy.context, [good])
                area.spaces.active.region_3d.view_distance = 120
                area.spaces.active.region_3d.view_location = (0, 0, 0)
            elif step == 5:
                snapshot("05_passed")
                good.hide_set(True)
                bpy.ops.mesh.primitive_cube_add(size=40)
                normal = bpy.context.object
                normal.name = "Направление поверхности"
                normal.color = (0.18, 0.46, 0.72, 1)
                bm = bmesh.new()
                bm.from_mesh(normal.data)
                bm.faces.ensure_lookup_table()
                bm.faces[0].normal_flip()
                bm.to_mesh(normal.data)
                bm.free()
                normal.data.update()
                addon.results.refresh_results(bpy.context, [normal])
            elif step == 6:
                snapshot("06_normals")
                bpy.ops.printcheck.recalculate_normals()
            elif step == 7:
                snapshot("07_repaired")
                normal.hide_set(True)
                bpy.ops.mesh.primitive_cube_add(size=40)
                small = bpy.context.object
                small.name = "Близкие вершины"
                small.color = (0.18, 0.46, 0.72, 1)
                for vertex in small.data.vertices:
                    if vertex.co.z > 0:
                        vertex.co.x = 0
                        vertex.co.y = 0
                small.data.update()
                scene.printcheck.show_merge_options = True
                addon.results.refresh_results(bpy.context, [small])
            elif step == 8:
                snapshot("08_merge")
                addon.results.refresh_results(bpy.context, [good, normal, small])
            elif step == 9:
                snapshot("09_batch")
                scene.printcheck.size_x = 175
                scene.printcheck.preset_name = "Мой принтер"
                bpy.ops.printcheck.save_preset()
                addon.results.refresh_results(bpy.context, [small])
                for r in area.regions:
                    if r.type == "UI":
                        print("PRINTCHECK_UI_WIDTH", r.width, flush=True)
                bpy.ops.printcheck.edit_preset("INVOKE_DEFAULT")
            elif step == 10:
                snapshot("10_preset_dialog")
                bpy.context.window.event_simulate(type="ESC", value="PRESS")
                bpy.context.window.event_simulate(type="ESC", value="RELEASE")
            elif step == 11:
                small.hide_set(True)
                bm = bmesh.new()
                for size, center in [(40, (0, 0, 0)), (3, (0, 0, 0)), (1, (28, 0, 0))]:
                    vertices = bmesh.ops.create_cube(bm, size=size)["verts"]
                    bmesh.ops.translate(bm, verts=vertices, vec=center)
                mesh = bpy.data.meshes.new("Три части")
                bm.to_mesh(mesh)
                bm.free()
                parts_object = bpy.data.objects.new("Деталь с фрагментами", mesh)
                scene.collection.objects.link(parts_object)
                parts_object.color = (0.18, 0.46, 0.72, 1)
                addon.operators.activate_object(bpy.context, parts_object)
                area.spaces.active.region_3d.view_distance = 150
                area.spaces.active.region_3d.view_location = (0, 0, 0)
                addon.results.refresh_results(bpy.context, [parts_object])
            elif step == 12:
                snapshot("11_parts")
                bpy.ops.printcheck.show_part()
            elif step == 13:
                snapshot("12_part_selected")
                bpy.ops.object.mode_set(mode="OBJECT")
                bpy.context.window.event_simulate(type="MOUSEMOVE", value="NOTHING", x=850, y=680)
            elif step == 14:
                bpy.ops.wm.call_menu(name="PRINTCHECK_MT_presets")
            elif step == 15:
                snapshot("13_presets_menu")
                bpy.context.window.event_simulate(type="ESC", value="PRESS")
                bpy.context.window.event_simulate(type="ESC", value="RELEASE")
            elif step == 16:
                bpy.context.window.event_simulate(type="MOUSEMOVE", value="NOTHING", x=850, y=680)
            elif step == 17:
                bpy.ops.printcheck.save_preset("INVOKE_DEFAULT")
            elif step == 18:
                snapshot("14_new_preset")
                bpy.context.window.event_simulate(type="ESC", value="PRESS")
                bpy.context.window.event_simulate(type="ESC", value="RELEASE")
            elif step == 19:
                bpy.ops.wm.quit_blender()
                return None
        for a in bpy.context.screen.areas:
            a.tag_redraw()
        step += 1
        return 0.8
    except Exception:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(advance, first_interval=1.0)
