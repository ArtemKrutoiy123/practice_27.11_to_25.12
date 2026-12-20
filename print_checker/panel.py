import bpy

from .operators import issue_selection_mode
from .presets import preset_status
from .results import current_result, result_is_stale, result_objects

def paragraph(layout, text, context):
    scale = context.preferences.system.ui_scale
    width = max(22, int((context.region.width - 52 * scale) / (6.7 * scale)))
    column = layout.column(align=True)
    for line in text.split("\n"):
        part = ""
        for word in line.split():
            if part and len(part) + len(word) + 1 > width:
                column.label(text=part)
                part = word
            else:
                part = (part + " " + word).strip()
        column.label(text=part)

def draw_issue(layout, issue, item, context):
    box = layout.box()
    title = f"{issue.title} · {issue.count}" if issue.count else issue.title
    box.prop(issue, "expanded", text=title, emboss=False)
    if not issue.expanded:
        return
    paragraph(box, issue.detail, context)
    if issue_selection_mode(issue.kind):
        label = "Найти в исходной сетке" if item.has_modifiers else "Показать проблему"
        box.operator("printcheck.show_issue", text=label, icon="VIEWZOOM").kind = issue.kind
    if issue.kind == "TINY":
        box.operator("printcheck.merge_vertices", icon="AUTOMERGE_ON")
        settings = context.scene.printcheck
        box.prop(settings, "show_merge_options", emboss=False,
                 icon="TRIA_DOWN" if settings.show_merge_options else "TRIA_RIGHT")
        if settings.show_merge_options:
            box.prop(settings, "merge_distance")
    elif issue.kind == "NORMALS":
        box.operator("printcheck.recalculate_normals", icon="ORIENTATION_NORMAL")

class printcheck_ul_results(bpy.types.UIList):
    bl_idname = "PRINTCHECK_UL_Results"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        if result_is_stale(context.scene, item):
            icon, label = "FILE_REFRESH", "Обновить"
        elif item.status == "OK":
            icon, label = "CHECKMARK", "В порядке"
        else:
            icon, label = "ERROR", f"{len(item.issues)} пробл."
        name = item.object_ref.name if item.object_ref else item.object_name + " (удалена)"
        layout.label(text=name, icon=icon)
        layout.label(text=label)

def draw_parts(layout, item, context):
    box = layout.box()
    box.prop(item, "show_parts", text=f"Несвязанные части · {item.part_count}",
             emboss=False, icon="TRIA_DOWN" if item.show_parts else "TRIA_RIGHT")
    if not item.show_parts:
        return
    box.template_list("UI_UL_list", "printcheck_parts", item, "parts", item, "active_part",
                      rows=min(4, len(item.parts)))
    if 0 <= item.active_part < len(item.parts):
        part = item.parts[item.active_part]
        paragraph(box, " × ".join(f"{v:.3g}" for v in part.dimensions) + " мм", context)
        box.label(text=f"Вершин: {part.vertex_count} · Граней: {part.face_count}")
        row = box.row()
        row.enabled = item.parts_selectable
        row.operator("printcheck.show_part", icon="VIEWZOOM")
    if not item.parts_selectable:
        paragraph(box, "Для выбора исходных частей отключите показ модификаторов и проверьте снова.", context)

class printcheck_pt_panel(bpy.types.Panel):
    bl_label = "Проверка перед печатью"
    bl_idname = "PRINTCHECK_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "3D-печать"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.printcheck
        selected = [obj for obj in context.selected_objects if obj.type == "MESH"]
        units_valid = scene.unit_settings.system != "NONE"

        row = layout.row(align=True)
        row.prop(settings, "printer", text="Принтер")
        row.menu("PRINTCHECK_MT_presets", text="Пресеты")
        size = " × ".join(f"{v:g}" for v in (settings.size_x, settings.size_y, settings.size_z))
        header, body = layout.panel("printcheck_volume", default_closed=True)
        header.label(text=size + " мм")
        if body:
            for prop in ("size_x", "size_y", "size_z"):
                body.prop(settings, prop)
        if preset_status["load_error"]:
            paragraph(layout, "Не удалось прочитать сохранённые принтеры. Встроенные доступны.", context)

        row = layout.row()
        previous = result_objects(context)
        can_check = context.mode in {"OBJECT", "EDIT_MESH"}
        row.enabled = units_valid and bool(selected or previous) and can_check
        if settings.results and (not selected or set(selected) == set(previous)):
            label = "Проверить снова"
        elif len(selected) > 1:
            label = f"Проверить модели · {len(selected)}"
        else:
            label = "Проверить модель"
        op = row.operator("printcheck.check", text=label, icon="VIEWZOOM")
        op.use_previous = not bool(selected)
        row = layout.row()
        row.enabled = can_check
        op = row.operator("printcheck.check", text="Проверить все модели", icon="FILE_REFRESH")
        op.all_models = True
        if not units_valid:
            paragraph(layout, "Укажите единицы сцены ниже, чтобы определить размер в миллиметрах.", context)
        elif not selected and not settings.results:
            layout.label(text="Выберите модель в сцене.")

        item = current_result(context)
        if item:
            total = len(settings.results)
            if total > 1:
                stale = sum(result_is_stale(scene, result) for result in settings.results)
                errors = sum(result.status == "ERROR" for result in settings.results)
                if stale:
                    layout.label(text=f"Ожидают проверки: {stale} из {total}", icon="FILE_REFRESH")
                elif errors:
                    layout.label(text=f"С проблемами: {errors} из {total}", icon="ERROR")
                else:
                    layout.label(text=f"Проверено деталей: {total}", icon="CHECKMARK")
                layout.template_list("PRINTCHECK_UL_Results", "", settings, "results",
                                     settings, "active_result", rows=min(4, total))

            box = layout.box()
            row = box.row()
            name = item.object_ref.name if item.object_ref else item.object_name
            row.label(text=name, icon="MESH_DATA")
            row.operator("printcheck.select_result", text="", icon="VIEWZOOM")
            stale = result_is_stale(scene, item)
            if stale:
                box.label(text="Проверка устарела", icon="FILE_REFRESH")
            elif item.issues:
                box.label(text="Нужно исправить", icon="ERROR")
            else:
                box.label(text="Проблем не найдено", icon="CHECKMARK")
            size = " × ".join(f"{value:.2f}" for value in item.dimensions)
            paragraph(box, size + " мм", context)

            if not stale:
                for issue in item.issues:
                    draw_issue(layout, issue, item, context)
                if item.part_count > 1:
                    draw_parts(layout, item, context)
            if context.mode == "EDIT_MESH":
                layout.operator("printcheck.select_result", text="Вернуться к детали", icon="LOOP_BACK")

        header, body = layout.panel("printcheck_advanced", default_closed=units_valid)
        header.label(text="Дополнительно")
        if body:
            body.prop(settings, "use_project_limit")
            if settings.use_project_limit:
                body.prop(settings, "project_limit")
            body.prop(scene.unit_settings, "system", text="Система единиц")
            body.prop(scene.unit_settings, "scale_length", text="Метров / ед.")
            paragraph(body, "Для миллиметров: Metric, 0.001.", context)
