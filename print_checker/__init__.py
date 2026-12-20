import bpy
from bpy.props import EnumProperty, PointerProperty

from . import mesh, operators, panel, presets, reports, results, settings

bl_info = {
    "name": "Print checker",
    "location": "3D View → N → 3D-печать",
    "description": "Проверка моделей, поиск проблемной геометрии и точечные исправления",
    "category": "Mesh",
}

classes = (
    settings.printcheck_issue, settings.printcheck_part, settings.printcheck_result, settings.printcheck_settings,
    presets.printcheck_ot_save_preset, presets.printcheck_ot_edit_preset, presets.printcheck_ot_delete_preset,
    presets.printcheck_ot_restore_presets, presets.printcheck_mt_presets,
    operators.printcheck_ot_check, operators.printcheck_ot_select, operators.printcheck_ot_show_issue, operators.printcheck_ot_show_part,
    operators.printcheck_ot_merge, operators.printcheck_ot_normals, panel.printcheck_ul_results,
    panel.printcheck_pt_panel,
)

def addon_handlers():
    return (
        (bpy.app.handlers.depsgraph_update_post, results.track_changes),
        (bpy.app.handlers.load_post, results.invalidate_results),
        (bpy.app.handlers.load_post, reports.load_check_report),
        (bpy.app.handlers.save_post, reports.publish_check_report),
        (bpy.app.handlers.undo_post, results.invalidate_results),
        (bpy.app.handlers.redo_post, results.invalidate_results),
    )

def register():
    presets.load_presets()
    settings.printcheck_settings.__annotations__["printer"] = EnumProperty(
        name="Принтер", items=presets.get_printer_items, default=presets.default_printer_number(), update=presets.change_printer)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.printcheck = PointerProperty(type=settings.printcheck_settings)
    for handlers, callback in addon_handlers():
        # Blender сохраняет эти обработчики при открытии другого файла.
        handlers.append(bpy.app.handlers.persistent(callback))
    bpy.app.timers.register(results.invalidate_results, first_interval=0.0)

def unregister():
    if bpy.app.timers.is_registered(results.invalidate_results):
        bpy.app.timers.unregister(results.invalidate_results)
    for handlers, callback in addon_handlers():
        if callback in handlers:
            handlers.remove(callback)
    reports.pending_checks.clear()
    results.mesh_snapshots.clear()
    del bpy.types.Scene.printcheck
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
