import os

import bpy

from .files import read_json, write_json

pending_checks = {}

def publish_check_report(filepath, operator=None):
    if not filepath:
        return
    report_path = filepath + ".print-check.json"
    data, error = read_json(report_path)
    old_results = data.get("objects", [])
    if not error and (not isinstance(old_results, list) or any(
        not isinstance(item, dict) for item in old_results
    )):
        error = "Неверный формат отчёта."
    if not error:
        previous = {}
        for item in old_results:
            name = item.get("name")
            if isinstance(name, str) and previous.get(name, {}).get("status") != "issues":
                previous[name] = {field: item[field] for field in
                                  ("name", "status", "dimensions_mm", "open_edges", "issues") if field in item}
        previous.update(pending_checks)
        names = {obj.name for scene in bpy.data.scenes for obj in scene.objects if obj.type == "MESH"}
        objects = [previous.get(name, {"name": name, "status": "unchecked"}) for name in sorted(names)]
        error = write_json(report_path, {"objects": objects})
    if not error:
        pending_checks.clear()
    elif operator:
        operator.report({"WARNING"}, f"Не удалось сохранить отчёт: {error}")
    else:
        print(f"Не удалось сохранить отчёт: {error}")

def load_check_report(filepath):
    pending_checks.clear()
    if filepath and os.path.isfile(filepath + ".print-check.json"):
        publish_check_report(filepath)
