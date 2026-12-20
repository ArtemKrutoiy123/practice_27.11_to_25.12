import bmesh
import bpy
from bpy.props import BoolProperty, StringProperty

from .mesh import connected_parts, copy_mesh, geometry_elements
from .reports import publish_check_report
from .results import current_result, refresh_results, result_is_stale, result_objects

def focus_selection(context):
    """Приближает выделенное в 3D View; фоновые проверки не требуют окна."""
    if bpy.app.background:
        return
    for area in context.screen.areas:
        if area.type == "VIEW_3D":
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            if region:
                with context.temp_override(area=area, region=region):
                    bpy.ops.view3d.view_selected(use_all_regions=False)
            return

def activate_object(context, obj):
    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for selected in context.selected_objects:
        selected.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj

def action_object(context, operator, action="show"):
    item = current_result(context)
    obj = item.object_ref if item else None
    if obj is None or obj.type != "MESH" or obj.name not in context.view_layer.objects:
        message = "Деталь отсутствует в текущем слое. Повторите проверку."
    elif action != "select" and result_is_stale(context.scene, item):
        message = "Модель или настройки изменены. Повторите проверку."
    elif context.mode not in {"OBJECT", "EDIT_MESH"}:
        message = "Переключитесь в Object Mode."
    elif action == "repair" and (not obj.is_editable or obj.data.shape_keys):
        message = "Нужна редактируемая деталь без Shape Keys."
    elif action != "repair" and (obj.hide_select or not obj.visible_get() or (action == "show" and not obj.is_editable)):
        message = "Для выделения нужна доступная деталь."
    else:
        return obj
    operator.report({"ERROR" if action == "repair" else "WARNING"}, message)
    return None

def issue_selection_mode(kind):
    return {"TINY": "FACE", "LOOSE": "VERT", "BOUNDARY": "EDGE",
            "NON_MANIFOLD": "EDGE", "NORMALS": "EDGE"}.get(kind)

class printcheck_ot_check(bpy.types.Operator):
    bl_idname = "printcheck.check"
    bl_label = "Проверить модели"
    bl_description = "Проверить размеры и поверхность выделенных моделей"

    use_previous: BoolProperty(default=False, options={"HIDDEN"})
    all_models: BoolProperty(default=False, options={"HIDDEN"})

    def execute(self, context):
        if not self.all_models and context.scene.unit_settings.system == "NONE":
            self.report({"ERROR"}, "Укажите систему единиц в разделе «Дополнительно».")
            return {"CANCELLED"}
        if context.mode not in {"OBJECT", "EDIT_MESH"}:
            self.report({"ERROR"}, "Переключитесь в Object Mode.")
            return {"CANCELLED"}
        if context.mode == "EDIT_MESH":
            bpy.ops.object.mode_set(mode="OBJECT")
        if self.all_models:
            active_scene, active_layer = context.scene, context.view_layer
            checked = set()
            scenes = sorted(bpy.data.scenes, key=lambda scene: scene != active_scene)
            for scene in scenes:
                if scene.unit_settings.system == "NONE":
                    continue
                layer = active_layer if scene == active_scene else scene.view_layers[0]
                models = {}
                for view_layer in sorted(scene.view_layers, key=lambda item: item != layer):
                    for obj in view_layer.objects:
                        if obj.type == "MESH" and obj.name not in checked and obj not in models:
                            models[obj] = view_layer
                if models:
                    with context.temp_override(scene=scene, view_layer=layer):
                        refresh_results(context, models, layers=models)
                    checked.update(obj.name for obj in models)
            self.report({"INFO"}, f"Проверено моделей: {len(checked)}.")
        else:
            objects = result_objects(context) if self.use_previous else [
                obj for obj in context.selected_objects if obj.type == "MESH"]
            if not objects:
                self.report({"ERROR"}, "Выберите хотя бы одну модель Mesh.")
                return {"CANCELLED"}
            refresh_results(context, objects)
        if not bpy.data.filepath:
            self.report({"INFO"}, "Сохраните .blend, чтобы результат появился в менеджере проектов.")
        else:
            publish_check_report(bpy.data.filepath, self)
        return {"FINISHED"}

class printcheck_ot_select(bpy.types.Operator):
    bl_idname = "printcheck.select_result"
    bl_label = "Показать деталь"
    bl_description = "Выделить деталь из результата и приблизить её в окне"

    def execute(self, context):
        obj = action_object(context, self, "select")
        if obj is None:
            return {"CANCELLED"}
        activate_object(context, obj)
        focus_selection(context)
        return {"FINISHED"}

def show_elements(context, obj, indices, mode):
    activate_object(context, obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    for elements in (bm.faces, bm.edges, bm.verts):
        elements.ensure_lookup_table()
        for element in elements:
            element.select_set(False)
    bm.select_mode = {mode}
    context.tool_settings.mesh_select_mode = (mode == "VERT", mode == "EDGE", mode == "FACE")
    elements = {"FACE": bm.faces, "VERT": bm.verts, "EDGE": bm.edges}[mode]
    for index in indices:
        elements[index].hide_set(False)
        elements[index].select_set(True)
    if mode == "VERT":
        # Скрытая ранее часть тоже должна стать видимой целиком.
        for edge in bm.edges:
            if all(v.select for v in edge.verts):
                edge.hide_set(False)
        for face in bm.faces:
            if all(v.select for v in face.verts):
                face.hide_set(False)
    bm.select_flush_mode()
    bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
    focus_selection(context)

def select_mesh_elements(context, operator, kind=""):
    obj = action_object(context, operator)
    if obj is None:
        return {"CANCELLED"}

    item = current_result(context)
    if kind:
        mode = issue_selection_mode(kind)
        if not mode:
            return {"CANCELLED"}
    else:
        mode = "VERT"
        if not item.parts_selectable:
            operator.report({"WARNING"}, "Отключите показ модификаторов и повторите проверку.")
            return {"CANCELLED"}
        elif not 0 <= item.active_part < len(item.parts):
            return {"CANCELLED"}
        seed = item.parts[item.active_part].seed

    if context.mode == "EDIT_MESH":
        bpy.ops.object.mode_set(mode="OBJECT")
    bm = copy_mesh(obj.data)
    try:
        if kind:
            bm.transform(obj.matrix_world)
            mm = context.scene.unit_settings.scale_length * 1000
            indices = geometry_elements(bm, mm)[kind]
        else:
            indices = []
            for group in connected_parts(bm):
                if seed in group:
                    indices = group
                    break
    finally:
        bm.free()
    if not indices:
        operator.report({"WARNING"}, "В исходной сетке нет элементов для выделения. Повторите проверку.")
        return {"CANCELLED"}
    show_elements(context, obj, indices, mode)
    operator.report({"INFO"}, f"Выделено элементов: {len(indices)}.")
    return {"FINISHED"}

class printcheck_ot_show_part(bpy.types.Operator):
    bl_idname = "printcheck.show_part"
    bl_label = "Показать часть"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return select_mesh_elements(context, self)

class printcheck_ot_show_issue(bpy.types.Operator):
    bl_idname = "printcheck.show_issue"
    bl_label = "Показать проблему"
    bl_options = {"REGISTER", "UNDO"}

    kind: StringProperty()

    def execute(self, context):
        if not self.kind:
            return {"CANCELLED"}
        return select_mesh_elements(context, self, self.kind)

def repair_geometry(context, operator, operation):
    """Меняет только исходную сетку одной детали. Модификаторы не применяются."""
    obj = action_object(context, operator, "repair")
    if obj is None:
        return {"CANCELLED"}
    matrix = obj.matrix_world.copy()
    if matrix.determinant() == 0:
        operator.report({"ERROR"}, "Невозможно обработать деталь с нулевым масштабом.")
        return {"CANCELLED"}
    if context.mode == "EDIT_MESH":
        bpy.ops.object.mode_set(mode="OBJECT")
    bm = copy_mesh(obj.data)
    try:
        if operation == "MERGE":
            before = len(bm.verts)
            bm.transform(matrix)
            distance = context.scene.printcheck.merge_distance / (context.scene.unit_settings.scale_length * 1000)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=distance)
            changed = before - len(bm.verts)
            bm.transform(matrix.inverted())
            message = f"Объединено вершин: {changed}."
        else:
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            changed = bool(bm.faces)
            message = "Направление граней пересчитано."
        if changed:
            if obj.data.users > 1 or obj.data.library:
                obj.data = obj.data.copy()
            bm.to_mesh(obj.data)
            obj.data.update()
    finally:
        bm.free()
    refresh_results(context, result_objects(context))
    publish_check_report(bpy.data.filepath)
    operator.report({"INFO"}, message + " Проверка обновлена. Отмена: Ctrl+Z.")
    return {"FINISHED"}

class printcheck_ot_merge(bpy.types.Operator):
    bl_idname = "printcheck.merge_vertices"
    bl_label = "Объединить близкие вершины"
    bl_description = "Объединить близкие вершины исходной сетки; отмена через Ctrl+Z"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return repair_geometry(context, self, "MERGE")

class printcheck_ot_normals(bpy.types.Operator):
    bl_idname = "printcheck.recalculate_normals"
    bl_label = "Пересчитать направление"
    bl_description = "Согласовать направление граней исходной сетки; отмена через Ctrl+Z"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return repair_geometry(context, self, "NORMALS")
