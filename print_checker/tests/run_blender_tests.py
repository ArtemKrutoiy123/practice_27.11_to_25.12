"""Запуск: blender --background --factory-startup --python-exit-code 1 --python этот_файл.py"""
import sys
import json
import math
from pathlib import Path

import bmesh
import bpy


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
# Проверки не должны изменять настоящие пользовательские пресеты.
addon.presets.preset_path = lambda: OUTPUT / "test_printers.json"
Path(addon.presets.preset_path()).write_text("{}", encoding="utf-8")
addon.register()
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
settings = scene.printcheck
passed = []


def check(condition, title):
    assert condition, title
    passed.append(title)


def cube(name, size):
    bpy.ops.mesh.primitive_cube_add(size=size)
    obj = bpy.context.object
    obj.name = name
    return obj


def select_only(*objects):
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    if objects:
        bpy.context.view_layer.objects.active = objects[0]
    bpy.context.view_layer.update()


check(settings.printer == "A1_MINI", "Начальный пресет — A1 mini")
settings.printer = "MK4S"
check((settings.size_x, settings.size_y, settings.size_z) == (250, 210, 220),
      "Выбор принтера заполняет все три размера")
settings.size_x = 240
check(settings.printer == "CUSTOM", "Ручной ввод переключает на пользовательский")
settings.preset_name = "Учебный принтер"
check(bpy.ops.printcheck.save_preset() == {"FINISHED"}, "Пользовательский пресет сохранён")
first_key = settings.printer
settings.printer = "A1"
settings.printer = first_key
check((settings.size_x, settings.size_y, settings.size_z) == (240, 210, 220),
      "Сохранённый пресет повторно выбирается")
settings.size_z = 200
check(settings.printer == "CUSTOM" and addon.presets.saved_printers[first_key]["size"][2] == 220,
      "Редактирование не перезаписывает сохранённый пресет")
settings.preset_name = "Второй принтер"
bpy.ops.printcheck.save_preset()
second_key = settings.printer
second_number = next(item[3] for item in addon.presets.printer_items if item[0] == second_key)
settings.printer = first_key
bpy.ops.printcheck.delete_preset()
check(next(item[3] for item in addon.presets.printer_items if item[0] == second_key) == second_number,
      "Удаление одного пресета не меняет идентификатор другого")
addon.unregister()
addon.register()
settings = scene.printcheck
settings.printer = second_key
check(settings.size_z == 200, "Пресеты восстанавливаются после повторной регистрации")
settings.printer = "A1_MINI"

small = cube("Куб 100 мм", 100)
bpy.context.view_layer.update()
dimensions, status, message = addon.mesh.check_mesh(small, scene, settings)
check(status == "OK" and all(abs(value - 100) < 0.001 for value in dimensions),
      "Замкнутый куб 100 мм проходит проверки")
settings.use_project_limit = True
limit = cube("Ровно 150 мм", 150)
bpy.context.view_layer.update()
check(addon.mesh.check_mesh(limit, scene, settings)[1] == "OK", "Ровно 150 мм допустимы")
oversized = cube("Куб 160 мм", 160)
bpy.context.view_layer.update()
check("предел проекта" in addon.mesh.check_mesh(oversized, scene, settings)[2],
      "160 мм помещаются в A1 mini, но превышают предел проекта")
settings.use_project_limit = False
check(addon.mesh.check_mesh(oversized, scene, settings)[1] == "OK", "Предел проекта можно выключить")
too_big = cube("Куб 181 мм", 181)
bpy.context.view_layer.update()
check("области принтера" in addon.mesh.check_mesh(too_big, scene, settings)[2],
      "Превышение области принтера обнаружено")
settings.use_project_limit = True

small.scale = (2, 1, 1)
bpy.context.view_layer.update()
dimensions, status, message = addon.mesh.check_mesh(small, scene, settings)
check(abs(dimensions[0] - 200) < 0.001 and status == "ERROR",
      "Масштаб объекта учитывается при вычислении размеров")
small.scale = (1, 1, 1)
small.rotation_euler.z = math.pi / 4
bpy.context.view_layer.update()
check(abs(addon.mesh.check_mesh(small, scene, settings)[0][0] - math.sqrt(2) * 100) < 0.001,
      "Поворот учитывается в размерах по осям принтера")
small.rotation_euler.z = 0
small.location = (1000, 500, -200)
bpy.context.view_layer.update()
check(abs(addon.mesh.check_mesh(small, scene, settings)[0][0] - 100) < 0.001,
      "Положение в сцене не влияет на размеры отдельной детали")
modifier = small.modifiers.new("Увеличение для проверки", "SOLIDIFY")
modifier.thickness = 10
modifier.offset = 1
bpy.context.view_layer.update()
check(addon.mesh.check_mesh(small, scene, settings)[0][0] > 100,
      "Включённые модификаторы учитываются без применения")
small.modifiers.remove(modifier)
small.scale.x = -1
bpy.context.view_layer.update()
check(addon.mesh.check_mesh(small, scene, settings)[1] == "OK", "Зеркальное преобразование само по себе не считается дефектом")
small.scale.x = 1

hole = cube("Куб с отверстием", 80)
bm = bmesh.new()
bm.from_mesh(hole.data)
bm.faces.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES_ONLY")
bm.to_mesh(hole.data)
bm.free()
hole.data.update()
bpy.context.view_layer.update()
check("Открытые края: 4" in addon.mesh.check_mesh(hole, scene, settings)[2],
      "Отверстие в сетке обнаружено")

flipped = cube("Куб с перевёрнутой гранью", 60)
bm = bmesh.new()
bm.from_mesh(flipped.data)
bm.faces.ensure_lookup_table()
bm.faces[0].normal_flip()
bm.to_mesh(flipped.data)
bm.free()
flipped.data.update()
bpy.context.view_layer.update()
check("несогласованно" in addon.mesh.check_mesh(flipped, scene, settings)[2],
      "Несогласованное направление соседних граней обнаружено")

empty_mesh = bpy.data.meshes.new("Пустая сетка")
empty = bpy.data.objects.new("Пустая деталь", empty_mesh)
scene.collection.objects.link(empty)
bpy.context.view_layer.update()
check(addon.mesh.check_mesh(empty, scene, settings)[1] == "ERROR", "Пустая сетка обрабатывается")
wire_mesh = bpy.data.meshes.new("Ребро и точка")
wire_mesh.from_pydata([(0, 0, 0), (10, 0, 0), (5, 5, 0)], [(0, 1)], [])
wire = bpy.data.objects.new("Лишняя геометрия", wire_mesh)
scene.collection.objects.link(wire)
bpy.context.view_layer.update()
message = addon.mesh.check_mesh(wire, scene, settings)[2]
check("нет граней" in message and "Отдельные вершины: 1" in message
      and "Некорректные соединения: 1" in message, "Проволочное ребро и изолированная вершина обнаружены")
degenerate_mesh = bpy.data.meshes.new("Вырожденный треугольник")
degenerate_mesh.from_pydata([(0, 0, 0), (1, 0, 0), (2, 0, 0)], [], [(0, 1, 2)])
degenerate = bpy.data.objects.new("Вырожденная грань", degenerate_mesh)
scene.collection.objects.link(degenerate)
bpy.context.view_layer.update()
check("Очень малые грани: 1" in addon.mesh.check_mesh(degenerate, scene, settings)[2],
      "Грань нулевой площади обнаружена")

scene.unit_settings.scale_length = 1
metric = cube("Куб 0.1 метра", 0.1)
bpy.context.view_layer.update()
check(abs(addon.mesh.check_mesh(metric, scene, settings)[0][0] - 100) < 0.001,
      "Метровая сцена корректно пересчитывается в миллиметры")
scene.unit_settings.scale_length = 0.001
select_only(small, hole, oversized)
check(bpy.ops.printcheck.check() == {"FINISHED"} and len(settings.results) == 3,
      "Пакетная проверка выбранных деталей работает")
metadata = settings.checked_settings
settings.printer = "A1"
check(all(addon.results.result_is_stale(scene, item) for item in settings.results),
      "Изменение принтера делает прежние результаты устаревшими")
check(settings.checked_settings == metadata,
      "Результат хранит настройки последней проверки до её повторения")
settings.active_result = 0
check(bpy.ops.printcheck.select_result() == {"FINISHED"}
      and bpy.context.object == settings.results[0].object_ref,
      "Выбор строки позволяет выделить соответствующую деталь")

scene.unit_settings.system = "NONE"
try:
    bpy.ops.printcheck.check()
except RuntimeError as error:
    check("систему единиц" in str(error), "Проверка без системы единиц заблокирована")
else:
    raise AssertionError("Ожидалось сообщение об отсутствии единиц")
check(settings.checked_settings == metadata, "Отказ в проверке сохраняет предыдущие результаты")
scene.unit_settings.system = "METRIC"
select_only()
try:
    bpy.ops.printcheck.check()
except RuntimeError as error:
    check("хотя бы одну" in str(error), "Проверка без выбранных Mesh заблокирована")
else:
    raise AssertionError("Ожидалось сообщение об отсутствии Mesh")

# Сохранение .blend проверяет, что настройки и результаты сериализуются.
settings.printer = second_key
blend_file = OUTPUT / "test_results.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(blend_file))
bpy.ops.wm.open_mainfile(filepath=str(blend_file))
settings = bpy.context.scene.printcheck
check(settings.printer == second_key and len(settings.results) == 3,
      "Настройки, сохранённый пресет и результаты переживают открытие .blend")
addon.unregister()
Path(addon.presets.preset_path()).write_text('{"USER_101": {"name": "Bad", "size": [0, 10, 10]}}', encoding="utf-8")
addon.register()
check(bool(addon.presets.preset_status["load_error"]) and not addon.presets.saved_printers,
      "Повреждённый файл пресетов не мешает включить аддон")
addon.unregister()
Path(addon.presets.preset_path()).write_text("{}", encoding="utf-8")

summary = {"blender": bpy.app.version_string, "passed": len(passed), "checks": passed}
(OUTPUT / "test_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("PRINTCHECK_TESTS_OK " + json.dumps(summary, ensure_ascii=False))
