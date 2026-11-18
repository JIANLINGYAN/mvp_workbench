"""Apply the generated layout patch through MCP (file form).

`tools/tymphany-layout-patch.py` writes `_layout-patch.xml`; the patch is
~220 KB, so it is handed to `apply_layout_xml` as a file instead of being
inlined into the tool argument.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "projects/TymphanyPA/mcp-steps"
xml_file = P / "_layout-patch.xml"
xml = xml_file.read_text(encoding="utf-8")
steps = [
    {
        "tool": "apply_layout_xml",
        "args": {
            "path": "projects/TymphanyPA/TymphanyPA.eez-project",
            "file": xml_file.relative_to(ROOT).as_posix(),
            "mode": "patch",
            "export": False,
        },
    }
]
(P / "_patch-only.json").write_text(json.dumps(steps), encoding="utf-8")
print("xml bytes", len(xml), "->", xml_file.relative_to(ROOT).as_posix())