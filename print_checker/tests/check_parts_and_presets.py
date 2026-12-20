"""Blender integration: disconnected parts and complete preset management (v2.1)."""
import sys
import json
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / "parts_presets_printers.json"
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


def islands(name, cubes):
    bm = bmesh.new()
    for size, center in cubes:
        vertices = bmesh.ops.create_cube(bm, size=size)["verts"]
        bmesh.ops.translate(bm, verts=vertices, vec=Vector(center))
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def refresh(obj):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    addon.results.refresh_results(bpy.context, [obj])
    bpy.context.view_layer.update()
    return settings.results[0]


def rejected(call):
    try:
        return call() == {"CANCELLED"}
    except RuntimeError:
        return True


model = islands("Три замкнутые части", [(10, (0, 0, 0)), (1, (0, 0, 0)), (0.2, (20, 0, 0))])
item = refresh(model)
check(item.part_count == 3 and len(item.parts) == 3, "Найден внешний объём, вложенная оболочка и отдельный фрагмент")
check(item.status == "OK" and not item.issues, "Несвязанные замкнутые части сами по себе не являются ошибкой")
check(all(p.vertex_count == 8 and p.face_count == 6 for p in item.parts), "В частях посчитаны вершины и грани")
check(all(abs(p.dimensions[0] - size) < 0.0001 for p, size in zip(item.parts, (0.2, 1, 10))),
      "Части отсортированы по физическому размеру, начиная с небольших")
check(item.parts_selectable, "Части исходной сетки доступны для выделения")
before = addon.mesh.object_snapshot(model, bpy.context.evaluated_depsgraph_get())
for index, expected_center in enumerate((20, 0, 0)):
    item.active_part = index
    check(bpy.ops.printcheck.show_part() == {"FINISHED"}, f"Часть {index + 1} можно показать")
    bm = bmesh.from_edit_mesh(model.data)
    selected = [v for v in bm.verts if v.select]
    check(len(selected) == 8 and sum(f.select for f in bm.faces) == 6
          and abs(sum(v.co.x for v in selected) / 8 - expected_center) < 0.0001,
          f"При показе части {index + 1} выделяется только её поверхность")
bm = bmesh.from_edit_mesh(model.data)
for face in bm.faces:
    if face.select:
        face.hide_set(True)
bmesh.update_edit_mesh(model.data, loop_triangles=False, destructive=False)
check(bpy.ops.printcheck.show_part() == {"FINISHED"}, "Скрытую часть можно снова показать")
bm = bmesh.from_edit_mesh(model.data)
check(sum(f.select and not f.hide for f in bm.faces) == 6,
      "При показе скрытой части становятся видны все её грани")
check(addon.mesh.object_snapshot(model, bpy.context.evaluated_depsgraph_get()) == before,
      "Показ частей не меняет геометрию")
check(not addon.results.result_is_stale(scene, item), "Выделение разных частей сохраняет актуальность проверки")
bpy.ops.object.mode_set(mode="OBJECT")

model.scale = (2, 3, 4)
item = refresh(model)
check(all(abs(a - b) < 0.0001 for a, b in zip(item.parts[0].dimensions, (0.4, 0.6, 0.8))),
      "Размер части учитывает неравномерный масштаб")
model.scale = (1, 1, 1)
scene.unit_settings.scale_length = 1
item = refresh(model)
check(abs(item.parts[0].dimensions[0] - 200) < 0.01, "Размеры частей переведены из метров в миллиметры")
scene.unit_settings.scale_length = 0.001
coincident = islands("Совпадающие оболочки", [(2, (0, 0, 0)), (2, (0, 0, 0))])
check(refresh(coincident).part_count == 2, "Совпадающие координаты не подменяют реальную связность")
single = islands("Одна часть", [(10, (0, 0, 0))])
item = refresh(single)
check(item.part_count == 1 and not item.parts and item.status == "OK", "У связной модели нет лишнего списка частей")
mesh = bpy.data.meshes.new("Пустая сетка")
empty = bpy.data.objects.new("Пустой объект", mesh)
scene.collection.objects.link(empty)
item = refresh(empty)
check(item.part_count == 0 and item.status == "ERROR", "Пустая сетка обрабатывается без фиктивной части")
points_mesh = bpy.data.meshes.new("Точки и ребро")
points_mesh.from_pydata([(0, 0, 0), (1, 0, 0), (4, 0, 0)], [(0, 1)], [])
points = bpy.data.objects.new("Несвязанные точки", points_mesh)
scene.collection.objects.link(points)
item = refresh(points)
check(item.part_count == 2 and [p.vertex_count for p in item.parts] == [1, 2],
      "Отдельная вершина и отдельное ребро определяются как разные части")
check(item.status == "ERROR" and any(i.kind == "NO_FACES" for i in item.issues),
      "Информация о частях не скрывает существующие ошибки сетки")

# Changing topology disables selection, while deformation alone keeps the mapping valid.
array_modifier = single.modifiers.new("Вторая часть", "ARRAY")
array_modifier.count = 2
array_modifier.relative_offset_displace = (2, 0, 0)
item = refresh(single)
check(item.part_count == 2 and not item.parts_selectable, "Подсчитаны части, созданные модификатором")
check(bpy.ops.printcheck.show_part() == {"CANCELLED"} and bpy.context.mode == "OBJECT",
      "Части результата модификатора не выделяют случайные исходные вершины")
single.modifiers.remove(array_modifier)
deform = model.modifiers.new("Деформация", "SIMPLE_DEFORM")
deform.deform_method = "TAPER"
deform.factor = 0.1
item = refresh(model)
check(item.parts_selectable and item.part_count == 3, "Деформация без смены связей сохраняет возможность выделить часть")
check(bpy.ops.printcheck.show_part() == {"FINISHED"}, "Выделение доступно после модификатора деформации")
bpy.ops.object.mode_set(mode="OBJECT")
model.modifiers.remove(deform)
item = refresh(model)
model.data.vertices[0].co.x += 0.1
model.data.update()
bpy.context.view_layer.update()
check(bpy.ops.printcheck.show_part() == {"CANCELLED"}, "После изменения модели требуется повторная проверка перед выбором части")

many = islands("Много фрагментов", [(0.01 + i * 0.01, (i, 0, 0)) for i in range(105)])
item = refresh(many)
check(item.part_count == 105 and len(item.parts) == 100, "Большое число частей ограничивает подробный список, сохраняя общий счёт")
check(max(p.dimensions[0] for p in item.parts) < 1.01, "При ограничении списка сохранены самые маленькие фрагменты")

# All preset actions are reachable even before dimensions have been changed.
check(hasattr(bpy.types, "PRINTCHECK_MT_presets"), "Меню пресетов зарегистрировано независимо от изменений размеров")
check(bpy.ops.printcheck.save_preset(preset_name="Новый принтер", size=(201, 202, 203)) == {"FINISHED"},
      "Новый принтер создаётся сразу с названием и размерами")
key = settings.printer
check((settings.size_x, settings.size_y, settings.size_z) == (201, 202, 203),
      "Созданный пресет выбран и заполняет размеры")
check(bpy.ops.printcheck.edit_preset(preset_key=key, preset_name="Мой изменённый", size=(210, 211, 212)) == {"FINISHED"},
      "Свой пресет можно переименовать и изменить")
check(settings.printer == key and addon.presets.saved_printers[key]["size"] == [210, 211, 212],
      "Редактирование сохраняет идентификатор пользовательского пресета")
settings.printer = "A1_MINI"
other_scene = bpy.data.scenes.new("Вторая сцена с принтером")
other_scene.printcheck.printer = "A1_MINI"
check(bpy.ops.printcheck.edit_preset(preset_key="A1_MINI", preset_name="Мой A1 mini", size=(170, 171, 172)) == {"FINISHED"},
      "Стандартный принтер доступен для редактирования")
check(addon.presets.standard_printers()["A1_MINI"]["size"] == [180, 180, 180]
      and addon.presets.get_printers()["A1_MINI"]["size"] == [170, 171, 172],
      "Изменения стандарта хранятся отдельно от исходных значений")
check(other_scene.printcheck.size_x == 170, "Редактирование выбранного пресета обновляет другую сцену с ним")
original_number = next(p[3] for p in addon.presets.printer_items if p[0] == "MK4S")
settings.printer = "A1"
check(bpy.ops.printcheck.delete_preset() == {"FINISHED"}, "Ненужный стандартный принтер удаляется из списка")
check("A1" not in addon.presets.get_printers() and settings.printer == "CUSTOM"
      and (settings.size_x, settings.size_y, settings.size_z) == (256, 256, 256),
      "Удаление сохраняет размеры и переключает сцену на ручной вариант")
check(next(p[3] for p in addon.presets.printer_items if p[0] == "MK4S") == original_number,
      "Удаление стандартного пресета не сдвигает номера соседних")
settings.printer = "A1_MINI"
check(bpy.ops.printcheck.delete_preset() == {"FINISHED"} and other_scene.printcheck.printer == "CUSTOM",
      "Удаление активного пресета корректно обрабатывает все сцены")
settings.printer = key
settings.size_x = 213
check(addon.presets.editable_preset(settings) == key, "После ручной правки доступно управление исходным пресетом")
bpy.ops.printcheck.delete_preset()
check(key not in addon.presets.saved_printers and settings.source_printer == "CUSTOM",
      "Удаление после ручной правки не оставляет ссылку на удалённую запись")
bpy.ops.printcheck.save_preset(preset_name="Bambu Lab A1", size=(220, 221, 222))
replacement = settings.printer
# Fresh registration simulates another Blender run reading the persisted file.
addon.unregister()
addon.register()
settings = scene.printcheck
check("A1" not in addon.presets.get_printers() and "A1_MINI" not in addon.presets.get_printers()
      and replacement in addon.presets.get_printers(), "Удаления и свои пресеты сохраняются после повторного включения")
fresh_scene = bpy.data.scenes.new("Новая сцена после удаления стандартного")
check(fresh_scene.printcheck.printer == "CUSTOM", "Новая сцена не ссылается на удалённый начальный пресет")
check(bpy.ops.printcheck.restore_presets() == {"FINISHED"}, "Стандартные пресеты можно восстановить")
check(all(addon.presets.get_printers()[k] == v for k, v in addon.presets.standard_printers().items()),
      "Восстановлены стандартные названия и размеры")
check(replacement in addon.presets.saved_printers and addon.presets.saved_printers[replacement]["name"] != "Bambu Lab A1"
      and addon.presets.saved_printers[replacement]["size"] == [220, 221, 222],
      "Восстановление сохраняет свои данные даже при совпавшем имени")
settings.printer = "A1_MINI"
bpy.ops.printcheck.edit_preset(preset_key="A1_MINI", preset_name="A1 mini для проекта", size=(175, 176, 177))
addon.unregister()
addon.register()
settings = scene.printcheck
check(addon.presets.get_printers()["A1_MINI"]["size"] == [175, 176, 177],
      "Правка стандартного пресета сохраняется после повторного включения")
check(rejected(lambda: bpy.ops.printcheck.save_preset(preset_name="A1 mini для проекта", size=(1, 1, 1))),
      "Создание отклоняет повторяющееся название")
check(rejected(lambda: bpy.ops.printcheck.edit_preset(preset_key="MK4S", preset_name="   ", size=(1, 1, 1))),
      "Редактирование отклоняет пустое название")

# Write errors must not update in-memory presets or silently drop data.
before = Path(addon.presets.preset_path()).read_bytes()
state = json.loads(json.dumps(addon.presets.get_printers()))
write = addon.presets.write_json

def denied(*args, **kwargs):
    return "Test: write denied"

addon.presets.write_json = denied
check(rejected(lambda: bpy.ops.printcheck.save_preset(preset_name="Не записан", size=(1, 1, 1))),
      "Ошибка записи при создании показана пользователю")
check(rejected(lambda: bpy.ops.printcheck.edit_preset(preset_key="A1_MINI", preset_name="Не записан", size=(1, 1, 1))),
      "Ошибка записи при редактировании показана пользователю")
settings.printer = "A1_MINI"
check(rejected(lambda: bpy.ops.printcheck.delete_preset()), "Ошибка записи при удалении показана пользователю")
check(rejected(lambda: bpy.ops.printcheck.restore_presets()), "Ошибка записи при восстановлении показана пользователю")
check(addon.presets.get_printers() == state and Path(addon.presets.preset_path()).read_bytes() == before,
      "Неудачные записи сохраняют прежние данные на диске и в памяти")
addon.presets.write_json = write

# Legacy file is read without rewriting; next deliberate change migrates it.
addon.unregister()
legacy = {"USER_12345": {"name": "Старый пресет", "size": [190, 191, 192]}}
Path(addon.presets.preset_path()).write_text(json.dumps(legacy), encoding="utf-8")
legacy_bytes = Path(addon.presets.preset_path()).read_bytes()
addon.register()
settings = scene.printcheck
check(addon.presets.saved_printers == legacy and Path(addon.presets.preset_path()).read_bytes() == legacy_bytes,
      "Файл пресетов прежней версии читается без потери и самопроизвольной перезаписи")
settings.printer = "USER_12345"
bpy.ops.printcheck.edit_preset(preset_key="USER_12345", preset_name="Перенесённый", size=(193, 194, 195))
check(json.loads(Path(addon.presets.preset_path()).read_text(encoding="utf-8"))["USER_12345"]["size"] == [193, 194, 195],
      "Формат обновляется при явном сохранении пресета")
addon.unregister()
Path(addon.presets.preset_path()).write_text('{"version": 2, "custom": {}, "overrides": {}, "hidden": ["bad"]}', encoding="utf-8")
addon.register()
settings = scene.printcheck
check(bool(addon.presets.preset_status["load_error"]) and set(addon.presets.get_printers()) == set(addon.presets.standard_printers()),
      "Повреждённые настройки не скрывают встроенные принтеры")
corrupt = Path(addon.presets.preset_path()).read_bytes()
check(rejected(lambda: bpy.ops.printcheck.save_preset(preset_name="Не затирать", size=(1, 1, 1)))
      and Path(addon.presets.preset_path()).read_bytes() == corrupt, "Сохранение не затирает повреждённый файл")

# Structured connected-parts information survives saving, with recheck required on load.
item = refresh(model)
path = OUTPUT / "parts_results.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path))
bpy.ops.wm.open_mainfile(filepath=str(path))
scene = bpy.context.scene
settings = scene.printcheck
check(settings.results[0].part_count == 3 and len(settings.results[0].parts) == 3,
      "Части и их размеры сохраняются в blend")
check(addon.results.result_is_stale(scene, settings.results[0]), "После открытия файла данные о частях требуют повторной проверки")
bpy.ops.wm.read_factory_settings(use_empty=True)
addon.unregister()
summary = {"blender": bpy.app.version_string, "passed": len(passed), "checks": passed}
(OUTPUT / "parts_presets_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("PRINTCHECK_PARTS_PRESETS_OK " + json.dumps(summary, ensure_ascii=False))
