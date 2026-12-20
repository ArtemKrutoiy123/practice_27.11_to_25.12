import bpy

from .mesh import analyze_object, object_snapshot
from .presets import default_printer_number, get_printers, printer_items
from .reports import pending_checks

mesh_snapshots = {}

def settings_signature(scene):
    settings = scene.printcheck
    return repr((scene.unit_settings.system, scene.unit_settings.scale_length,
                 settings.size_x, settings.size_y, settings.size_z,
                 settings.use_project_limit,
                 settings.project_limit if settings.use_project_limit else None))

def result_is_stale(scene, item):
    return (item.stale or item.object_ref is None
            or scene.printcheck.checked_settings != settings_signature(scene))

def track_changes(scene, depsgraph):
    """Сравниваем сетку только у деталей, обновлённых Blender."""
    snapshots = mesh_snapshots.get(scene)
    if not snapshots:
        return
    changed = {update.id.original for update in depsgraph.updates
               if update.is_updated_geometry or update.is_updated_transform}
    for item in scene.printcheck.results:
        obj = item.object_ref
        if item.stale or obj is None:
            continue
        snapshot = snapshots.get(obj)
        if snapshot and changed.intersection({obj, obj.data, obj.parent}) and object_snapshot(obj, depsgraph) != snapshot:
            item.stale = True
            del snapshots[obj]
            pending_checks[obj.name] = {"name": obj.name, "status": "stale"}

def invalidate_results(*_):
    # После открытия файла и Undo прежний результат нужно подтвердить заново.
    mesh_snapshots.clear()
    valid_numbers = {item[3] for item in printer_items}
    printers = get_printers()
    for scene in bpy.data.scenes:
        settings = scene.printcheck
        if settings.get("printer", default_printer_number()) not in valid_numbers:
            settings.printer = "CUSTOM"
        if settings.source_printer not in printers:
            settings.source_printer = "CUSTOM"
        for item in settings.results:
            item.stale = True

def current_result(context):
    settings = context.scene.printcheck
    if 0 <= settings.active_result < len(settings.results):
        return settings.results[settings.active_result]
    return None

def result_objects(context):
    return [item.object_ref for item in context.scene.printcheck.results
            if item.object_ref is not None and item.object_ref.type == "MESH"
            and item.object_ref.name in context.view_layer.objects]

def refresh_results(context, objects, layers=None):
    """Обновляет весь набор результатов, сохраняя выбранную деталь."""
    objects = list(dict.fromkeys(objects))
    settings = context.scene.printcheck
    previous = current_result(context)
    active_object = previous.object_ref if previous else None
    scene = context.scene
    mesh_snapshots.pop(scene, None)
    context.view_layer.update()
    settings.results.clear()
    graphs = {}
    snapshots = {}
    signature = settings_signature(scene)
    for obj in sorted(objects, key=lambda item: item.name):
        layer = layers[obj] if layers else context.view_layer
        if layer.name not in graphs:
            with context.temp_override(scene=scene, view_layer=layer):
                graphs[layer.name] = context.evaluated_depsgraph_get()
        item = settings.results.add()
        item.object_ref = obj
        item.object_name = obj.name
        result = analyze_object(obj, scene, settings, graphs[layer.name])
        snapshots[obj] = result["snapshot"]
        item.has_modifiers = any(modifier.show_viewport for modifier in obj.modifiers)
        item.dimensions = result["dimensions"]
        item.part_count = result["part_count"]
        item.parts_selectable = result["parts_selectable"]
        for number, data in enumerate(result["parts"], 1):
            part = item.parts.add()
            part.seed = data["seed"]
            part.vertex_count = data["vertex_count"]
            part.face_count = data["face_count"]
            part.dimensions = data["dimensions"]
            part.name = f"Часть {number} · {max(part.dimensions):.3g} мм"
        priority = ["SIZE", "LIMIT", "EMPTY", "NO_FACES", "TINY", "NORMALS", "BOUNDARY", "NON_MANIFOLD", "LOOSE"]
        problems = sorted(result["issues"], key=lambda problem: priority.index(problem["kind"]))
        for index, problem in enumerate(problems):
            issue = item.issues.add()
            issue.kind = problem["kind"]
            issue.title = problem["title"]
            issue.detail = problem["detail"]
            issue.count = problem["count"]
            issue.expanded = index == 0
        item.status = "ERROR" if item.issues else "OK"
        item.message = "\n".join(f"{issue.title}: {issue.count}. {issue.detail}" if issue.count
                                 else f"{issue.title}. {issue.detail}" for issue in item.issues) or "Базовые проверки пройдены."
        pending_checks[obj.name] = {
            "name": obj.name,
            "status": "issues" if item.issues else "passed",
            "dimensions_mm": [round(value, 2) for value in item.dimensions],
            "open_edges": sum(issue.count for issue in item.issues if issue.kind == "BOUNDARY"),
            "issues": [f"{issue.title}: {issue.count}" if issue.count else issue.title
                       for issue in item.issues if issue.kind != "BOUNDARY"],
        }
    settings.checked_settings = signature
    settings.active_result = next((i for i, item in enumerate(settings.results)
                                  if item.object_ref == active_object), 0)
    mesh_snapshots[scene] = snapshots
