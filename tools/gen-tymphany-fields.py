"""Emit the Model fields the regenerated menus reference but the IR lacks.

The menus changed shape (ON/OFF rows became toggles), so some `adj_*` fields are
new. Applying a menu that names a missing field is rejected, hence this diff.
"""
import json

NAME = "TymphanyPA"
PROJECT = "D:/work/AI_LVGL_TEST/AIDOGUI_MVP_Workbench/projects/%s/%s.eez-project" % (NAME, NAME)

ir = json.load(open("projects/%s/project.json" % NAME, encoding="utf-8"))
have = {f["name"] for f in ir["fields"]}

menus = json.load(open("projects/%s/mcp-steps/steps-92-menus.json" % NAME, encoding="utf-8"))
need = {}
for step in menus:
    m = step["args"]["menu"]
    for key in ("focus_field", "scroll_field", "adjust_field"):
        if key in m:
            need[m[key]] = "int"
    for it in m["items"]:
        if it.get("field"):
            need[it["field"]] = "bool" if it.get("kind") == "toggle" else "int"

missing = [(f, t) for f, t in need.items() if f not in have]
steps = [
    {
        "tool": "expose_model_field",
        "args": {
            "path": PROJECT,
            "field": f,
            "ctype": t,
            "init": 0,
        },
    }
    for f, t in missing
]
json.dump(steps, open("projects/%s/mcp-steps/steps-94-fields.json" % NAME, "w", encoding="utf-8"),
          indent=1)
print("fields referenced:", len(need), " missing:", len(missing))
for f, t in missing[:12]:
    print("  ", f, t)