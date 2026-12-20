import os

import bpy
from bpy.props import FloatVectorProperty, StringProperty

from .files import read_json, write_json

saved_printers = {}

printer_items = []

preset_status = {"load_error": ""}

def standard_printers():
    return {
        "A1_MINI": {"name": "Bambu Lab A1 mini", "size": [180, 180, 180]},
        "A1": {"name": "Bambu Lab A1", "size": [256, 256, 256]},
        "MK4S": {"name": "Original Prusa MK4S", "size": [250, 210, 220]},
    }

def preset_path():
    folder = bpy.utils.user_resource("CONFIG", path="print_checker", create=True)
    return os.path.join(folder, "printers.json")

def get_printers():
    printers = standard_printers()
    printers.update(saved_printers)
    return {key: printer for key, printer in printers.items() if printer}

def editable_preset(settings):
    printers = get_printers()
    if settings.printer in printers:
        return settings.printer
    if settings.source_printer in printers:
        return settings.source_printer
    return ""

def rebuild_printer_items():
    # Номера встроенных пресетов не сдвигаются после удаления соседнего.
    printer_items.clear()
    printer_items.append(("CUSTOM", "Пользовательский", "Ручные размеры", 0))
    default_numbers = {key: i for i, key in enumerate(standard_printers(), start=1)}
    for key, printer in get_printers().items():
        number = int(key[5:]) if key.startswith("USER_") else default_numbers[key]
        printer_items.append((key, printer["name"], "Область печати, мм", number))

def get_printer_items(self, context):
    return printer_items

def load_presets():
    saved_printers.clear()
    data, load_error = read_json(preset_path())
    if "version" in data:
        users = data.get("custom")
        overrides = data.get("overrides")
        hidden = data.get("hidden")
        if isinstance(users, dict) and isinstance(overrides, dict) and isinstance(hidden, list):
            data = dict(users)
            data.update(overrides)
            for key in hidden:
                if isinstance(key, str):
                    data[key] = None
                else:
                    load_error = "Неизвестный номер пресета."
        else:
            load_error = "Неверный формат пресетов."
    if not load_error:
        defaults = standard_printers()
        for key, printer in data.items():
            if key not in defaults and (not key.startswith("USER_") or not key[5:].isdigit()):
                load_error = "Неизвестный номер пресета."
                break
            if printer is None:
                continue
            elif not isinstance(printer, dict) or not isinstance(printer.get("name"), str):
                load_error = "Неверный формат пресета."
                break
            size = printer.get("size")
            if not isinstance(size, list) or len(size) != 3 or any(
                not isinstance(value, (int, float)) or not 0.01 <= value <= 10000 for value in size
            ):
                load_error = "Проверьте размеры пресета."
                break
            printer["name"] = printer["name"].strip()
        if not load_error:
            saved_printers.update(data)
    preset_status["load_error"] = load_error
    rebuild_printer_items()

def save_presets(operator, printers):
    if preset_status["load_error"]:
        operator.report({"ERROR"}, "Файл пресетов повреждён.")
        return False
    error = write_json(preset_path(), printers)
    if error:
        operator.report({"ERROR"}, f"Не удалось сохранить пресеты: {error}")
        return False

    before = get_printers()
    saved_printers.clear()
    saved_printers.update(printers)
    after = get_printers()
    for scene in bpy.data.scenes:
        settings = scene.printcheck
        if settings.printer not in after:
            settings.printer = "CUSTOM"
        if settings.source_printer not in after:
            settings.source_printer = "CUSTOM"
    rebuild_printer_items()
    for scene in bpy.data.scenes:
        settings = scene.printcheck
        key = settings.printer
        if key in after and before.get(key) != after[key]:
            change_printer(settings, bpy.context)
    return True

def change_printer(self, context):
    printer = get_printers().get(self.printer)
    if printer:
        self.source_printer = self.printer
        # Прямое присваивание не вызывает обработчик ручного изменения размеров.
        for field, value in zip(("size_x", "size_y", "size_z"), printer["size"]):
            self[field] = float(value)

def change_size(self, context):
    if self.printer != "CUSTOM":
        self.printer = "CUSTOM"

def default_printer_number():
    return 1 if "A1_MINI" in get_printers() else 0

def unique_printer_name(base, names):
    name, number = base, 2
    while name.casefold() in names:
        suffix = f" ({number})"
        name = base[:80 - len(suffix)] + suffix
        number += 1
    return name

class preset_form:
    preset_key: StringProperty(options={"HIDDEN"})
    preset_name: StringProperty(name="Название", maxlen=80)
    size: FloatVectorProperty(name="Область печати, мм", size=3, default=(180, 180, 180), min=0.01, max=10000)

    def invoke(self, context, event):
        settings = context.scene.printcheck
        if self.editing:
            self.preset_key = editable_preset(settings)
            if not self.preset_key:
                return {"CANCELLED"}
            self.preset_name = get_printers()[self.preset_key]["name"]
        else:
            names = {printer["name"].casefold() for printer in get_printers().values()}
            self.preset_name = unique_printer_name("Мой принтер", names)
        self.size = settings.size_x, settings.size_y, settings.size_z
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "preset_name")
        for index, axis in enumerate("XYZ"):
            self.layout.prop(self, "size", index=index, text=f"{axis}, мм")

    def execute(self, context):
        settings = context.scene.printcheck
        printers = get_printers()
        key = self.preset_key if self.editing else ""
        name = (self.preset_name or ("" if self.editing else settings.preset_name)).strip()
        names = {printer["name"].casefold() for item, printer in printers.items() if item != key}
        if self.editing and key not in printers:
            self.report({"ERROR"}, "Этот пресет больше не существует.")
            return {"CANCELLED"}
        elif not name or name.casefold() in names:
            self.report({"ERROR"}, "Введите новое непустое название пресета.")
            return {"CANCELLED"}

        size = list(self.size)
        if not self.editing:
            number = max((int(item[5:]) for item in saved_printers if item.startswith("USER_")), default=99)
            key = f"USER_{number + 1}"
            if not self.properties.is_property_set("size"):
                size = [settings.size_x, settings.size_y, settings.size_z]
        printers = dict(saved_printers)
        printers[key] = {"name": name, "size": size}
        if not save_presets(self, printers):
            return {"CANCELLED"}

        settings.preset_name = ""
        settings.printer = key
        self.report({"INFO"}, "Пресет обновлён." if self.editing else "Пресет сохранён.")
        return {"FINISHED"}

class printcheck_ot_save_preset(preset_form, bpy.types.Operator):
    bl_idname = "printcheck.save_preset"
    bl_label = "Новый пресет"
    editing = False

class printcheck_ot_edit_preset(preset_form, bpy.types.Operator):
    bl_idname = "printcheck.edit_preset"
    bl_label = "Изменить пресет"
    editing = True

class printcheck_ot_delete_preset(bpy.types.Operator):
    bl_idname = "printcheck.delete_preset"
    bl_label = "Удалить пресет"
    bl_description = "Убрать выбранный принтер из списка; размеры сцены сохранятся"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        settings = context.scene.printcheck
        key = editable_preset(settings)
        if not key:
            return {"CANCELLED"}
        printers = dict(saved_printers)
        if key in standard_printers():
            printers[key] = None
        else:
            del printers[key]
        if not save_presets(self, printers):
            return {"CANCELLED"}
        self.report({"INFO"}, "Пресет удалён. Размеры сцены сохранены.")
        return {"FINISHED"}

class printcheck_ot_restore_presets(bpy.types.Operator):
    bl_idname = "printcheck.restore_presets"
    bl_label = "Восстановить стандартные"
    bl_description = "Вернуть стандартные принтеры и их размеры; свои пресеты сохранятся"

    def execute(self, context):
        names = {printer["name"].casefold() for printer in standard_printers().values()}
        printers = {}
        for key, printer in saved_printers.items():
            if key.startswith("USER_"):
                name = unique_printer_name(printer["name"], names)
                printers[key] = {"name": name, "size": printer["size"]}
                names.add(name.casefold())
        if not save_presets(self, printers):
            return {"CANCELLED"}
        self.report({"INFO"}, "Стандартные пресеты восстановлены. Свои сохранены.")
        return {"FINISHED"}

class printcheck_mt_presets(bpy.types.Menu):
    bl_label = "Пресеты принтеров"
    bl_idname = "PRINTCHECK_MT_presets"

    def draw(self, context):
        layout = self.layout
        layout.operator("printcheck.save_preset", text="Создать…", icon="ADD")
        selected = layout.column()
        selected.enabled = bool(editable_preset(context.scene.printcheck))
        selected.operator("printcheck.edit_preset", text="Изменить…", icon="GREASEPENCIL")
        selected.operator("printcheck.delete_preset", text="Удалить…", icon="REMOVE")
        layout.separator()
        row = layout.row()
        row.enabled = any(key in saved_printers for key in standard_printers())
        row.operator("printcheck.restore_presets", icon="LOOP_BACK")
