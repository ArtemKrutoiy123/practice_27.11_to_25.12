import bpy
from bpy.props import (
    BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
    FloatVectorProperty, IntProperty, PointerProperty, StringProperty,
)

from .presets import change_printer, change_size, get_printer_items

class printcheck_issue(bpy.types.PropertyGroup):
    kind: StringProperty()
    title: StringProperty()
    detail: StringProperty()
    count: IntProperty()
    expanded: BoolProperty(default=False)

class printcheck_part(bpy.types.PropertyGroup):
    seed: IntProperty()
    vertex_count: IntProperty()
    face_count: IntProperty()
    dimensions: FloatVectorProperty(size=3)

class printcheck_result(bpy.types.PropertyGroup):
    object_ref: PointerProperty(type=bpy.types.Object)
    object_name: StringProperty()
    dimensions: FloatVectorProperty(size=3)
    status: StringProperty()
    message: StringProperty()
    issues: CollectionProperty(type=printcheck_issue)
    stale: BoolProperty(default=False)
    has_modifiers: BoolProperty(default=False)
    parts: CollectionProperty(type=printcheck_part)
    part_count: IntProperty()
    active_part: IntProperty(default=0)
    parts_selectable: BoolProperty(default=False)
    show_parts: BoolProperty(name="Несвязанные части", default=True)

class printcheck_settings(bpy.types.PropertyGroup):
    # Начальное значение динамического EnumProperty задаётся числом.
    printer: EnumProperty(name="Принтер", items=get_printer_items, default=1,
                          update=change_printer)
    size_x: FloatProperty(name="X, мм", default=180, min=0.01, max=10000, update=change_size)
    size_y: FloatProperty(name="Y, мм", default=180, min=0.01, max=10000, update=change_size)
    size_z: FloatProperty(name="Z, мм", default=180, min=0.01, max=10000, update=change_size)
    source_printer: StringProperty(default="A1_MINI")
    preset_name: StringProperty(name="Название", maxlen=80)
    use_project_limit: BoolProperty(name="Ограничить размеры по проекту", default=False)
    project_limit: FloatProperty(name="Предел по каждой оси, мм", default=150, min=0.01, max=10000)
    merge_distance: FloatProperty(
        name="Расстояние, мм", default=0.001, min=0.000001, max=1, precision=6,
        description="Больший порог может удалить полезные мелкие элементы. Отмена: Ctrl+Z",
    )
    results: CollectionProperty(type=printcheck_result)
    active_result: IntProperty(default=0)
    checked_settings: StringProperty()
    show_merge_options: BoolProperty(name="Порог объединения", default=False, options={"SKIP_SAVE"})
