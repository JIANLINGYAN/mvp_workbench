"""Move the reference probe scripts + specs out of the repo root.

The root held scratch files (_ref_*.js, _tymphany_*.json, _patch_*.py). The
ones the pipeline needs again are archived:
  tools/ref/*.js                        probe scripts (run in Node with a DOM stub)
  projects/TymphanyPA/mcp-steps/ref/*.json   the dumped registry / nav / back data
Everything else is deleted.
"""
import json, os, shutil

ROOT = os.getcwd()
PNAME = "TymphanyPA"
REF_TOOLS = os.path.join(ROOT, "tools", "ref")
REF_DATA = os.path.join(ROOT, "projects", PNAME, "mcp-steps", "ref")
os.makedirs(REF_TOOLS, exist_ok=True)
os.makedirs(REF_DATA, exist_ok=True)

# 1) probe scripts
for name, new in (
    ("_ref_app.js", "app.js"),          # the extracted <script> of the reference
    ("_ref_probe.js", "probe-registry.js"),
    ("_ref_spec.js", "probe-pages.js"),
    ("_ref_nav.js", "probe-nav.js"),
    ("_ref_back.js", "probe-back.js"),
    ("_ref_texts.js", "probe-texts.js"),
    ("_ref_tables.js", "probe-tables.js"),
    ("_ref_dump.js", "probe-dump.js"),
):
    src = os.path.join(ROOT, name)
    if os.path.exists(src):
        shutil.move(src, os.path.join(REF_TOOLS, new))

# 2) specs
for name, new in (
    ("_tymphany_spec.json", "spec.json"),
    ("_tymphany_nav.json", "nav.json"),
    ("_tymphany_back.json", "back.json"),
    ("_ref_pages.json", "registry.json"),
):
    src = os.path.join(ROOT, name)
    if os.path.exists(src):
        shutil.move(src, os.path.join(REF_DATA, new))

# 3) point the generators at the archived copies
SPEC = os.path.join("projects", PNAME, "mcp-steps", "ref", "spec.json").replace("\\", "/")
NAV = os.path.join("projects", PNAME, "mcp-steps", "ref", "nav.json").replace("\\", "/")
BACK = os.path.join("projects", PNAME, "mcp-steps", "ref", "back.json").replace("\\", "/")

p = "scripts/tymphany-build.mjs"
s = open(p, encoding="utf-8").read()
s = s.replace('path.join(ROOT, "_tymphany_spec.json")', 'path.join(ROOT, "%s")' % SPEC)
s = s.replace('path.join(ROOT, "_tymphany_nav.json")', 'path.join(ROOT, "%s")' % NAV)
s = s.replace('path.join(ROOT, "_tymphany_back.json")', 'path.join(ROOT, "%s")' % BACK)
open(p, "w", encoding="utf-8", newline="").write(s)

for f in ("tools/gen-tymphany-tables.py", "tools/gen-tymphany-readme.py"):
    s = open(f, encoding="utf-8").read()
    s = s.replace('"_tymphany_spec.json"', '"%s"' % SPEC)
    s = s.replace('"_tymphany_nav.json"', '"%s"' % NAV)
    s = s.replace('"_tymphany_back.json"', '"%s"' % BACK)
    open(f, "w", encoding="utf-8", newline="").write(s)

# 4) drop the scratch patchers
for f in os.listdir(ROOT):
    if f.startswith("_patch_") or f.startswith("_fix_"):
        os.remove(os.path.join(ROOT, f))

left = [f for f in os.listdir(ROOT) if f.startswith("_")]
print("archived tools:", len(os.listdir(REF_TOOLS)))
print("archived specs:", len(os.listdir(REF_DATA)))
print("root scratch left:", left or "(none)")