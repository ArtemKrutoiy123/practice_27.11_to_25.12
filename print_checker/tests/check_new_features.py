"""Интеграционные проверки версии 1.1: объединение вершин и редактирование пресетов."""
import sys
import json
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / "feature_printers.json"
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


check(settings.printer == "A1_MINI" and settings.size_x == 180, "По умолчанию выбран A1 mini")
settings.size_x = 179
check(settings.printer == "CUSTOM", "Ручной размер переключает на пользовательский вариант")
settings.size_x = 180
check(addon.presets.editable_preset(settings) == "A1_MINI", "При ручной настройке сохраняется исходный пресет")
settings.size_x = 200
settings.preset_name = "Первый"
bpy.ops.printcheck.save_preset()
key = settings.printer
check(addon.presets.get_printers()[key]["size"] == [200, 180, 180], "Сохраняются текущие ручные размеры")
result = bpy.ops.printcheck.edit_preset(preset_key=key, preset_name="Изменённый", size=(210, 220, 230))
check(result == {"FINISHED"} and addon.presets.saved_printers[key]["name"] == "Изменённый",
      "Редактирование меняет имя, сохраняя идентификатор пресета")
check((settings.size_x, settings.size_y, settings.size_z) == (210, 220, 230)
      and settings.source_printer == key, "Редактирование обновляет поля и сохраняет исходный пресет")
settings.size_z = 240
check(settings.printer == "CUSTOM" and settings.source_printer == key,
      "Ручная правка помнит исходный свой пресет для его редактирования")
try:
    bpy.ops.printcheck.edit_preset(preset_key=key, preset_name="Bambu Lab A1", size=(1, 2, 3))
except RuntimeError:
    check(addon.presets.saved_printers[key]["name"] == "Изменённый", "Нельзя переименовать свой пресет в имя встроенного")
else:
    raise AssertionError("Ожидался запрет занятого имени")
settings.printer = "A1_MINI"

# Замкнутый куб с дополнительной вырожденной гранью из дублированной вершины.
bpy.ops.mesh.primitive_cube_add(size=10)
obj = bpy.context.object
obj.name = "Merge_test"
vertices = [tuple(v.co) for v in obj.data.vertices]
faces = [tuple(face.vertices) for face in obj.data.polygons]
vertices.append(vertices[0])
faces.append((0, len(vertices) - 1, 1))
mesh = bpy.data.meshes.new("Сетка с дублем")
mesh.from_pydata(vertices, [], faces)
mesh.update()
obj.data = mesh
other = bpy.data.objects.new("Экземпляр общей сетки", mesh)
scene.collection.objects.link(other)
bpy.context.view_layer.update()
addon.results.refresh_results(bpy.context, [obj, other])
check("Очень малые" in settings.results[0].message, "Тестовая вырожденная грань обнаружена")
settings.active_result = next(i for i, item in enumerate(settings.results) if item.object_ref == obj)
settings.merge_distance = 0.001
check(bpy.ops.printcheck.merge_vertices() == {"FINISHED"}, "Кнопка Merge by Distance выполняется")
check(len(obj.data.vertices) == 8 and len(obj.data.polygons) == 6,
      "Дублированная вершина и вырожденная грань удалены")
check(len(other.data.vertices) == 9 and len(other.data.polygons) == 7 and obj.data != other.data,
      "Другой экземпляр общей сетки не изменён")
check(len(settings.results) == 2 and settings.results[settings.active_result].status == "OK",
      "Автопроверка сохраняет набор деталей и обновляет исправленный результат")
check("UNDO" in addon.operators.printcheck_ot_merge.bl_options, "Оператор включён в стандартную отмену Blender")

# Миллиметры должны учитывать неравномерный масштаб объекта и масштаб родителя.
def point_pair(name, distance, scale, parent=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata([(0, 0, 0), (distance, 0, 0)], [], [])
    pair = bpy.data.objects.new(name, data)
    scene.collection.objects.link(pair)
    pair.scale = scale
    pair.parent = parent
    bpy.context.view_layer.update()
    addon.results.refresh_results(bpy.context, [pair])
    settings.active_result = 0
    return pair


settings.merge_distance = 0.002
pair = point_pair("Неравномерный масштаб", 0.001, (10, 1, 1))
bpy.ops.printcheck.merge_vertices()
check(len(pair.data.vertices) == 2, "0.01 мм в мире не сливаются при пороге 0.002 мм")
settings.merge_distance = 0.02
bpy.ops.printcheck.merge_vertices()
check(len(pair.data.vertices) == 1, "Те же точки объединяются при пороге 0.02 мм")
scene.unit_settings.scale_length = 1
settings.merge_distance = 0.002
pair = point_pair("Метровая сцена", 0.000001, (1, 1, 1))
bpy.ops.printcheck.merge_vertices()
check(len(pair.data.vertices) == 1, "Порог в мм корректен в метровой сцене")
scene.unit_settings.scale_length = 0.001
parent = bpy.data.objects.new("Родитель", None)
scene.collection.objects.link(parent)
parent.scale = (10, 1, 1)
pair = point_pair("Масштаб родителя", 0.001, (1, 1, 1), parent)
bpy.ops.printcheck.merge_vertices()
check(len(pair.data.vertices) == 2, "Расстояние учитывает масштаб родителя")

# Никакие модификаторы автоматически не применяются.
modifier = pair.modifiers.new("Оставить модификатор", "WELD")
modifier.merge_threshold = 0.1
bpy.context.view_layer.update()
addon.results.refresh_results(bpy.context, [pair])
bpy.ops.printcheck.merge_vertices()
check(len(pair.modifiers) == 1, "Объединение не применяет и не удаляет модификаторы")
pair.shape_key_add(name="Basis")
bpy.context.view_layer.update()
addon.results.refresh_results(bpy.context, [pair])
try:
    bpy.ops.printcheck.merge_vertices()
except RuntimeError:
    check(len(pair.data.vertices) == 2, "Сетки с Shape Keys защищены от изменения топологии")
else:
    raise AssertionError("Ожидался отказ для Shape Keys")

# Проверяем реальную отмену в фоновом Blender с явно созданными шагами undo.
# В обычном интерфейсе шаг после оператора Blender создаёт самостоятельно.
settings = bpy.context.scene.printcheck
addon.results.refresh_results(bpy.context, [other])
settings.active_result = 0
bpy.context.preferences.edit.use_global_undo = True
bpy.ops.ed.undo_push(message="До объединения")
bpy.ops.printcheck.merge_vertices()
bpy.ops.ed.undo_push(message="После объединения")
check(len(other.data.vertices) == 8, "Перед отменой тестовая сетка исправлена")
bpy.ops.ed.undo()
other = bpy.data.objects.get("Экземпляр общей сетки")
check(other is not None and len(other.data.vertices) == 9,
      "Ctrl+Z восстанавливает геометрию до объединения")

summary = {"blender": bpy.app.version_string, "passed": len(passed), "checks": passed}
(OUTPUT / "features_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("PRINTCHECK_FEATURES_OK " + json.dumps(summary, ensure_ascii=False))
bpy.ops.wm.read_factory_settings(use_empty=True)
addon.unregister()
