"""Проверка штатной установки в отдельный тестовый профиль Blender."""
import json
from pathlib import Path
from uuid import uuid4

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "output"
result = bpy.ops.preferences.addon_install(filepath=str(ROOT / "print_checker.zip"), overwrite=True)
assert result == {"FINISHED"}, result
module = addon_utils.enable("print_checker", default_set=True, persistent=True)
assert module is not None
assert hasattr(bpy.types.Scene, "printcheck")
assert hasattr(bpy.types, "PRINTCHECK_PT_panel")
settings = bpy.context.scene.printcheck
assert settings.printer == "A1_MINI"
settings.size_x = 210
settings.preset_name = "Профиль установки " + uuid4().hex[:8]
assert bpy.ops.printcheck.save_preset() == {"FINISHED"}
assert Path(module.presets.preset_path()).exists()
assert module.results.track_changes in bpy.app.handlers.depsgraph_update_post
assert bpy.app.timers.is_registered(module.results.invalidate_results)
summary = {"blender": bpy.app.version_string, "installation": "OK",
           "module_file": module.__file__, "preset_file": str(module.presets.preset_path())}
addon_utils.disable("print_checker", default_set=True)
assert not hasattr(bpy.types.Scene, "printcheck")
assert module.results.track_changes not in bpy.app.handlers.depsgraph_update_post
assert not bpy.app.timers.is_registered(module.results.invalidate_results)
(OUTPUT / "installation_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
bpy.ops.wm.read_factory_settings(use_empty=True)
print("PRINTCHECK_INSTALL_OK " + json.dumps(summary, ensure_ascii=False))
