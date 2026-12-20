"""Сквозные проверки поиска дефектов, актуальности и контекстного исправления v2."""
import sys
import json
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / "workflow_printers.json"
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


def cube(name, size=10):
    bpy.ops.mesh.primitive_cube_add(size=size)
    obj = bpy.context.object
    obj.name = name
    return obj


def refresh(*objects):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    addon.results.refresh_results(bpy.context, list(objects))
    bpy.context.view_layer.update()
    return settings.results[0]


def stale():
    return addon.results.result_is_stale(scene, settings.results[0])


def edit_mesh(obj, edit):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    edit(bm)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    bpy.context.view_layer.update()


check(not settings.use_project_limit, "Ограничение учебного проекта выключено по умолчанию")
try:
    bpy.ops.printcheck.export_csv.get_rna_type()
except (KeyError, RuntimeError):
    check(True, "Экспорт CSV отсутствует среди зарегистрированных действий")
else:
    raise AssertionError("CSV всё ещё зарегистрирован")

obj = cube("Корректная деталь")
obj.scale = (2, 1, 1)
item = refresh(obj)
check(item.status == "OK" and not item.issues, "Неприменённый масштаб без дефектов не создаёт предупреждений")
check(not stale(), "Новый результат остаётся актуальным после обновления сцены")
obj.name = "Переименованная деталь"
bpy.context.view_layer.update()
check(not stale(), "Переименование не обесценивает проверку")
other = cube("Посторонняя деталь")
other.location.x = 20
bpy.context.view_layer.update()
check(not stale(), "Изменение посторонней детали не обесценивает результат")
obj.data.vertices[0].co.x += 0.1
obj.data.update()
bpy.context.view_layer.update()
check(stale(), "Сдвиг одной вершины обнаружен при прежнем числе элементов")
refresh(obj)
obj.location.x += 10
bpy.context.view_layer.update()
check(stale(), "Изменение преобразования делает результат устаревшим")
refresh(obj)
settings.size_x = 15
check(stale(), "Изменение области принтера сразу обесценивает результат")
settings.printer = "A1_MINI"
refresh(obj)
scene.unit_settings.scale_length = 1
check(stale(), "Изменение единиц сцены обесценивает результат")
scene.unit_settings.scale_length = 0.001
refresh(obj)
settings.use_project_limit = True
check(stale(), "Включение ограничения проекта требует повторной проверки")
settings.use_project_limit = False
refresh(obj)
settings.project_limit = 151
check(not stale(), "Выключенный предел проекта не влияет на актуальность")

# Изменение модификатора и его внешнего источника тоже должно обнаруживаться.
modifier = obj.modifiers.new("Толщина", "SOLIDIFY")
modifier.thickness = 0.1
refresh(obj)
modifier.thickness = 0.5
bpy.context.view_layer.update()
check(stale(), "Изменение параметра модификатора обнаружено")
obj.modifiers.remove(modifier)
control = bpy.data.objects.new("Смещение массива", None)
scene.collection.objects.link(control)
array_modifier = obj.modifiers.new("Зависимость от другого объекта", "ARRAY")
array_modifier.count = 2
array_modifier.use_relative_offset = False
array_modifier.use_object_offset = True
array_modifier.offset_object = control
refresh(obj)
control.location.x = 25
bpy.context.view_layer.update()
check(stale(), "Изменение внешнего источника модификатора обнаружено")
obj.modifiers.remove(array_modifier)
parent = bpy.data.objects.new("Родитель", None)
scene.collection.objects.link(parent)
obj.parent = parent
refresh(obj)
parent.scale.x = 2
bpy.context.view_layer.update()
check(stale(), "Изменение родителя обнаружено")
obj.parent = None

opened = cube("Открытая деталь")
edit_mesh(opened, lambda bm: bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES_ONLY"))
item = refresh(opened)
check(any(issue.kind == "BOUNDARY" and issue.count == 4 for issue in item.issues),
      "Проблема хранит тип и число открытых рёбер")
before = addon.mesh.object_snapshot(opened, bpy.context.evaluated_depsgraph_get())
check(bpy.ops.printcheck.show_issue(kind="BOUNDARY") == {"FINISHED"}, "Открытые края можно показать на модели")
bpy.context.view_layer.update()
bm = bmesh.from_edit_mesh(opened.data)
check(sum(edge.select for edge in bm.edges) == 4
      and all(edge.is_boundary for edge in bm.edges if edge.select), "Выделены ровно четыре проблемных ребра")
check(not stale(), "Показ проблемы не делает неизменённую геометрию устаревшей")
check(addon.mesh.object_snapshot(opened, bpy.context.evaluated_depsgraph_get()) == before,
      "Подсветка не меняет координаты и топологию")
# Изменение в Edit Mode проверяем после штатного обновления редактируемой сетки.
bm.verts[0].co.x += 0.25
bmesh.update_edit_mesh(opened.data)
bpy.context.view_layer.update()
check(stale(), "Правка вершины в Edit Mode обнаружена")
check(bpy.ops.printcheck.check() == {"FINISHED"} and bpy.context.mode == "OBJECT",
      "Повторная проверка доступна после перехода к проблемным элементам")
check(not stale(), "Повторная проверка снимает отметку об изменениях")

# Точки, грани и рёбра с неправильным направлением выбираются отдельно.
data = bpy.data.meshes.new("Малые грани")
data.from_pydata([(0, 0, 0), (1, 0, 0), (2, 0, 0), (4, 4, 4)], [], [(0, 1, 2)])
tiny = bpy.data.objects.new("Малая грань и лишняя точка", data)
scene.collection.objects.link(tiny)
refresh(tiny)
bpy.ops.printcheck.show_issue(kind="TINY")
bm = bmesh.from_edit_mesh(tiny.data)
check(sum(face.select for face in bm.faces) == 1, "Малые грани выделяются в режиме выбора граней")
bpy.ops.object.mode_set(mode="OBJECT")
refresh(tiny)
bpy.ops.printcheck.show_issue(kind="LOOSE")
bm = bmesh.from_edit_mesh(tiny.data)
check(sum(vertex.select for vertex in bm.verts) == 1
      and all(not vertex.link_edges for vertex in bm.verts if vertex.select),
      "Отдельная вершина выделяется без выделения поверхности")
bpy.ops.object.mode_set(mode="OBJECT")

flipped = cube("Неверное направление")
edit_mesh(flipped, lambda bm: bm.faces[0].normal_flip())
item = refresh(flipped)
check(any(i.kind == "NORMALS" and i.count == 4 for i in item.issues),
      "Несогласованное направление определяется на четырёх рёбрах")
bpy.ops.printcheck.show_issue(kind="NORMALS")
bm = bmesh.from_edit_mesh(flipped.data)
check(sum(edge.select for edge in bm.edges) == 4, "Граница перевёрнутой грани выделяется")
bpy.ops.object.mode_set(mode="OBJECT")
refresh(flipped)
copy = bpy.data.objects.new("Общая сетка до исправления", flipped.data)
scene.collection.objects.link(copy)
refresh(flipped, copy)
settings.active_result = next(i for i, item in enumerate(settings.results) if item.object_ref == flipped)
positions = [tuple(v.co) for v in flipped.data.vertices]
check(bpy.ops.printcheck.recalculate_normals() == {"FINISHED"}, "Направление граней исправляется отдельным действием")
check(next(i for i in settings.results if i.object_ref == flipped).status == "OK",
      "После пересчёта проблема направления устранена и результат обновлён")
check(positions == [tuple(v.co) for v in flipped.data.vertices], "Пересчёт направления сохраняет координаты")
check(copy.data != flipped.data and any(i["kind"] == "NORMALS" for i in addon.mesh.analyze_object(copy, scene, settings)["issues"]),
      "Исправление направления не меняет другой экземпляр общей сетки")
check(len(settings.results) == 2 and not any(addon.results.result_is_stale(scene, i) for i in settings.results),
      "Исправление сохраняет и обновляет весь набор проверенных моделей")

# Отмена пересчёта возвращает несогласованное направление.
refresh(copy)
bpy.context.preferences.edit.use_global_undo = True
bpy.ops.ed.undo_push(message="До пересчёта направления")
bpy.ops.printcheck.recalculate_normals()
bpy.ops.ed.undo_push(message="После пересчёта направления")
check(settings.results[0].status == "OK", "Пересчёт направления выполняется перед отменой")
bpy.ops.ed.undo()
scene = bpy.context.scene
settings = scene.printcheck
copy = bpy.data.objects["Общая сетка до исправления"]
opened = bpy.data.objects["Открытая деталь"]
obj = bpy.data.objects["Переименованная деталь"]
check(any(i["kind"] == "NORMALS" for i in addon.mesh.analyze_object(copy, scene, settings)["issues"]),
      "Отмена восстанавливает исходное направление граней")
check(stale(), "После отмены прежний результат требует новой проверки")

# Дефект, созданный модификатором, нельзя неверно выделять в исходной сетке.
masked = cube("Ошибка модификатора")
group = masked.vertex_groups.new(name="Часть")
group.add([0, 1, 2, 3], 1.0, "REPLACE")
mask = masked.modifiers.new("Маска", "MASK")
mask.vertex_group = group.name
item = refresh(masked)
check(item.has_modifiers and any(i.kind == "BOUNDARY" for i in item.issues),
      "Проверяется результат модификатора с открытыми краями")
check(bpy.ops.printcheck.show_issue(kind="BOUNDARY") == {"CANCELLED"},
      "Подсветка честно отказывает, если дефект существует только после модификатора")
check(bpy.context.mode == "OBJECT", "При отсутствии дефекта в исходной сетке режим не меняется")

# Удалённые объекты и загрузка файла требуют новой проверки.
refresh(obj)
bpy.data.objects.remove(obj, do_unlink=True)
bpy.context.view_layer.update()
check(stale(), "Удаление проверенной модели обнаружено")
refresh(opened)
file = OUTPUT / "workflow_results.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(file))
report_path = file.with_name(file.name + ".print-check.json")
report = json.loads(report_path.read_text(encoding="utf-8"))
by_name = {item["name"]: item for item in report["objects"]}
check("blend_mtime_ns" not in report and by_name[opened.name]["open_edges"] == 4
      and by_name[masked.name]["status"] == "issues",
      "Первое сохранение публикует результат для менеджера проектов")
bpy.ops.wm.open_mainfile(filepath=str(file))
scene = bpy.context.scene
settings = scene.printcheck
check(stale(), "Результаты после открытия файла требуют подтверждения")
check(settings.results[0].issues and settings.results[0].issues[0].kind == "BOUNDARY",
      "Структурированные проблемы сохраняются в blend")
bpy.ops.wm.save_as_mainfile(filepath=str(file))
check(json.loads(report_path.read_text(encoding="utf-8")) == report
      and "unchecked" in {item["status"] for item in report["objects"]},
      "Сохранение неизменённого файла сохраняет результаты и непроверенные модели")

clean = cube("Целая модель для менеджера")
check(bpy.ops.printcheck.check() == {"FINISHED"}, "Отдельная проверка второй модели выполняется")
rows = {item["name"]: item for item in json.loads(report_path.read_text(encoding="utf-8"))["objects"]}
check(rows[clean.name]["status"] == "passed" and rows["Открытая деталь"]["status"] == "issues",
      "Успешная проверка одной модели сохраняет дефект другой")

second_scene = bpy.data.scenes.new("Дополнительная сцена")
second_scene.unit_settings.system = "METRIC"
second_scene.unit_settings.scale_length = 0.002
second_scene.collection.objects.link(clean)
other = bpy.data.objects.new("Деталь из другой сцены", clean.data)
second_scene.collection.objects.link(other)
bpy.ops.object.select_all(action="DESELECT")
check(bpy.ops.printcheck.check(all_models=True) == {"FINISHED"}, "Массовая проверка не требует выделения")
objects = json.loads(report_path.read_text(encoding="utf-8"))["objects"]
rows = {item["name"]: item for item in objects}
check(rows[other.name]["dimensions_mm"] == [20.0, 20.0, 20.0]
      and rows["Открытая деталь"]["status"] == "issues",
      "Массовая проверка учитывает разные сцены и сохраняет найденные проблемы")
check(len(rows) == len(objects) and rows[clean.name]["dimensions_mm"] == [10.0, 10.0, 10.0]
      and all(set(item) <= {"name", "status", "dimensions_mm", "open_edges", "issues"} for item in objects),
      "У модели одна запись по имени, а в отчёте только поля результата")

bpy.ops.wm.read_factory_settings(use_empty=True)
addon.unregister()
check(addon.results.track_changes not in bpy.app.handlers.depsgraph_update_post,
      "Отключение аддона удаляет обработчик изменений")
check(addon.reports.publish_check_report not in bpy.app.handlers.save_post,
      "Отключение аддона удаляет обработчик отчёта")
summary = {"blender": bpy.app.version_string, "passed": len(passed), "checks": passed}
(OUTPUT / "workflow_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("PRINTCHECK_WORKFLOW_OK " + json.dumps(summary, ensure_ascii=False))
