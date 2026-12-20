"""Проверка исправления New_Heart в отдельной сцене без сохранения исходника."""
import sys
import json
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
sys.path.insert(0, str(ROOT.parent))
import print_checker as addon
addon.presets.preset_path = lambda: OUTPUT / "heart_printers.json"
Path(addon.presets.preset_path()).write_text("{}", encoding="utf-8")
addon.register()
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
settings = scene.printcheck
bpy.ops.wm.stl_import(filepath=r"D:\anatomy_project\exports\restart94_stl_only\New_Heart.stl")
obj = bpy.context.object
bpy.context.view_layer.update()
addon.results.refresh_results(bpy.context, [obj])
before = {"status": settings.results[0].status, "message": settings.results[0].message,
          "vertices": len(obj.data.vertices), "faces": len(obj.data.polygons), "parts": settings.results[0].part_count}
bpy.ops.printcheck.merge_vertices()
after = {"status": settings.results[0].status, "message": settings.results[0].message,
         "vertices": len(obj.data.vertices), "faces": len(obj.data.polygons), "parts": settings.results[0].part_count}
assert before["status"] == "ERROR" and after["status"] == "OK", (before, after)
assert after["vertices"] < before["vertices"]
summary = {"blender": bpy.app.version_string, "threshold_mm": settings.merge_distance,
           "before": before, "after": after}
(OUTPUT / "heart_repair_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("PRINTCHECK_HEART " + json.dumps(summary, ensure_ascii=False))
bpy.ops.wm.read_factory_settings(use_empty=True)
addon.unregister()
