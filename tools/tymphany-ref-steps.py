"""Write the reference-render MCP steps for every page (160x128).

The harness page is query-driven (`ref-flat.html?page=mainMenu`), so the
reference side is now ONE `render_reference` call with a `queries` list instead
of one HTML file per page plus 76 separate calls.

    node tools/tymphany-refs.mjs            # -> shots/reference-src/ref-flat.html
    python tools/tymphany-ref-steps.py      # -> mcp-steps/_refs.json
    node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/_refs.json

Page ids come from `.ref-harness/index.json` when the old harness exists,
otherwise from the project IR (screens that are not overlays).
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROJECT = ROOT / "projects" / "TymphanyPA"
IR = json.loads((PROJECT / "project.json").read_text(encoding="utf-8"))
overlays = {s["id"] for s in IR["screens"] if s.get("title", "").startswith("popup")}
ids = [s["id"] for s in IR["screens"] if s["id"] not in overlays]

index = ROOT / ".ref-harness" / "index.json"
if index.is_file():
    ids = [entry["id"] for entry in json.loads(index.read_text(encoding="utf-8"))
           if not entry.get("popup")]

only = set(sys.argv[1:])
if only:
    ids = [page for page in ids if page in only]

queries = ["page=" + page for page in ids]
steps = [{
    "tool": "render_reference",
    "args": {
        "html": "projects/TymphanyPA/shots/reference-src/ref-flat.html",
        "queries": queries,
        "out_dir": "projects/TymphanyPA/shots/reference",
        "width": 160,
        "height": 128,
    },
}]
out = PROJECT / "mcp-steps" / "_refs.json"
out.write_text(json.dumps(steps, indent=2), encoding="utf-8")
print(f"{len(queries)} pages -> {out}")