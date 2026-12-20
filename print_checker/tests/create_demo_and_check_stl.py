"""Проверка трёх настоящих STL и создание учебной демонстрации.
Исходники anatomy_project только читаются. Скрипт запускается в отдельном Blender.
"""
import sys
import json
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
OUTPUT.mkdir(parents=True, exist_ok=True)
EXAMPLES = ROOT / "examples"
EXAMPLES.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / "demo_printers.json"
Path(addon.presets.preset_path()).write_text("{}", encoding="utf-8")
bpy.ops.wm.read_factory_settings(use_empty=True)
addon.register()
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
settings = scene.printcheck

stl_root = Path(r"D:\anatomy_project\exports\restart94_stl_only")
names = ["Dry_J-01_01.stl", "New_Diaphragm.stl", "New_Airways.stl"]
records = []
for name in names:
    path = stl_root / name
    bpy.ops.wm.stl_import(filepath=str(path))
    obj = bpy.context.object
    bpy.context.view_layer.update()
    dimensions, status, message = addon.mesh.check_mesh(obj, scene, settings)
    assert status == "OK", (name, dimensions, message)
    records.append({"file": name, "dimensions_mm": list(dimensions),
                    "status": status, "message": message})
    bpy.data.objects.remove(obj, do_unlink=True)

# Шесть случаев для сценария «проверить → показать → исправить».
def make_cube(name, size, location, color):
    bpy.ops.mesh.primitive_cube_add(size=size, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.color = color
    return obj


normal = make_cube("01_Корректная_100мм", 100, (-260, 0, 50), (0.18, 0.46, 0.72, 1))
big = make_cube("02_Не_помещается_200мм", 200, (-60, 0, 100), (0.76, 0.25, 0.22, 1))
opened = make_cube("03_Открытые_края", 80, (120, 0, 40), (0.76, 0.25, 0.22, 1))
bm = bmesh.new()
bm.from_mesh(opened.data)
bmesh.ops.delete(bm, geom=[max(bm.faces, key=lambda face: face.calc_center_median().z)], context="FACES_ONLY")
bm.to_mesh(opened.data)
bm.free()
opened.data.update()
flipped = make_cube("04_Направление_граней", 60, (-180, 160, 30), (0.76, 0.25, 0.22, 1))
bm = bmesh.new()
bm.from_mesh(flipped.data)
bm.faces.ensure_lookup_table()
bm.faces[0].normal_flip()
bm.to_mesh(flipped.data)
bm.free()
flipped.data.update()
tiny = make_cube("05_Близкие_вершины", 50, (40, 160, 25), (0.76, 0.25, 0.22, 1))
# Четыре вершины верхней грани совпадают: поверхность выглядит пирамидой,
# но внутри ещё есть грань нулевой площади. Объединение убирает эту причину.
for vertex in tiny.data.vertices:
    if vertex.co.z > 0:
        vertex.co.x = 0
        vertex.co.y = 0
tiny.data.update()
bm = bmesh.new()
for size, center in [(60, (0, 0, 0)), (3, (0, 0, 0)), (1, (38, 0, 0))]:
    created = bmesh.ops.create_cube(bm, size=size)["verts"]
    bmesh.ops.translate(bm, verts=created, vec=center)
mesh = bpy.data.meshes.new("Три несвязанные оболочки")
bm.to_mesh(mesh)
bm.free()
parts = bpy.data.objects.new("06_Несвязанные_части", mesh)
scene.collection.objects.link(parts)
parts.location = (200, 160, 35)
parts.color = (0.18, 0.46, 0.72, 1)
for obj in (normal, big, opened, flipped, tiny, parts):
    obj.select_set(True)
bpy.context.view_layer.objects.active = normal
bpy.context.view_layer.update()
bpy.ops.printcheck.check()
assert [item.status for item in settings.results] == ["OK", "ERROR", "ERROR", "ERROR", "ERROR", "OK"]
assert not settings.use_project_limit
assert next(item for item in settings.results if item.object_ref == parts).part_count == 3
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.region_3d.view_distance = 900
            area.spaces.active.region_3d.view_location = (20, 0, 50)
            area.spaces.active.clip_end = 10000
            area.spaces.active.shading.color_type = "OBJECT"
            area.spaces.active.show_region_ui = True
bpy.ops.wm.save_as_mainfile(filepath=str(EXAMPLES / "demo.blend"))
summary = {"blender": bpy.app.version_string, "source": "anatomy_project/exports/restart94_stl_only",
           "files_checked": len(records), "results": records,
           "demo_statuses": [item.status for item in settings.results], "demo_parts": 3}
# Исправления испытываются в памяти после сохранения примеров с дефектами.
addon.results.refresh_results(bpy.context, [flipped])
bpy.ops.printcheck.recalculate_normals()
assert settings.results[0].status == "OK"
addon.results.refresh_results(bpy.context, [tiny])
bpy.ops.printcheck.merge_vertices()
assert settings.results[0].status == "OK"
summary["demo_repairs"] = 2
(OUTPUT / "real_stl_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("PRINTCHECK_REAL_STL_OK " + json.dumps(summary, ensure_ascii=False))
settings.results.clear()
bpy.ops.wm.read_factory_settings(use_empty=True)
addon.unregister()
