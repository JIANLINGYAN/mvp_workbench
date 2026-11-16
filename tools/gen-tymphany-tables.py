"""Emit the TymphanyPA user-layer tables + hooks.

Data comes from the reference probes:
  _tymphany_spec.json  page registry (ids, hints)
  _tymphany_nav.json   per-row action targets (page / popup / adjust)
"""
import json, re, os

ROOT = os.getcwd()
NAME = "TymphanyPA"
USER = os.path.join(ROOT, "projects", NAME, "user")
os.makedirs(USER, exist_ok=True)

spec = json.load(open("projects/TymphanyPA/mcp-steps/ref/spec.json", encoding="utf-8"))
nav = json.load(open("projects/TymphanyPA/mcp-steps/ref/nav.json", encoding="utf-8"))

popups = [p["id"] for p in spec if p["id"].startswith("popup")]
pop_index = {pid: i + 1 for i, pid in enumerate(popups)}

ENUM = lambda sid: "APP_SCREEN_" + re.sub(r"[^A-Za-z0-9]", "_", sid).upper()


def popup_title(pid):
    """Human title for the overlay (the reference builds some from data)."""
    known = {
        "popupRoadieDetect": "DETECTING INPUT",
        "popupRoadiePop": "Dynamic Microphone",
        "popupBTAudio": "Please, Audio pair\\nin 30 seconds",
        "popupBTControl": "Please, pair\\nin 30 seconds...",
        "popupLookForDevice": "Looking for device...",
        "popupTWSPair": "TWS STEREO IS PAIRING",
        "popupWirelessFound": "Device found",
        "popupWirelessPairing": "Pairing...",
        "popupBTPin": "PIN 123456\\nDo you want to connect?",
        "popupFactoryReset": "Factory reset?",
        "popupSleepModeWarning": "Enter sleep mode?",
        "popupSleepTimeWarning": "Set sleep time?",
    }
    if pid in known:
        return known[pid]
    for suffix, verb in (
        ("Reset", "Reset"),
        ("Preset", "Load Preset?"),
    ):
        if pid.endswith(suffix):
            return verb
    return pid.replace("popup", "")


lines = []
lines.append("/* USER CODE - generated once from the reference page registry.")
lines.append(" * Popup overlay table: which row opens which popup, and what it says.")
lines.append(" * Regenerate with tools/gen-tymphany-tables.py if the registry changes. */")
lines.append("#ifndef TY_POPUP_TABLES_H")
lines.append("#define TY_POPUP_TABLES_H")
lines.append("")
lines.append("#include \"app_model.h\"")
lines.append("")
lines.append("typedef struct { app_screen_id_t screen; int focus; int popup; } ty_popup_row_t;")
lines.append("typedef struct { const char * title; } ty_popup_t;")
lines.append("")
lines.append("/* index 0 is \"no popup\" so a plain int works as the model field. */")
lines.append("static const ty_popup_t TY_POPUPS[] = {")
lines.append('    { "" },')
for pid in popups:
    lines.append('    { "%s" }, /* %s */' % (popup_title(pid), pid))
lines.append("};")
lines.append("#define TY_POPUP_COUNT ((int)(sizeof(TY_POPUPS) / sizeof(TY_POPUPS[0])))")
lines.append("")
rows = []
for pid, targets in nav.items():
    if not targets or pid.startswith("popup"):
        continue
    for t in targets:
        if t.get("popup") and t["popup"] in pop_index:
            rows.append((pid, t["i"], pop_index[t["popup"]]))
lines.append("static const ty_popup_row_t TY_POPUP_ROWS[] = {")
for sid, focus, idx in rows:
    lines.append("    { %s, %d, %d }," % (ENUM(sid), focus, idx))
lines.append("};")
lines.append("#define TY_POPUP_ROW_COUNT ((int)(sizeof(TY_POPUP_ROWS) / sizeof(TY_POPUP_ROWS[0])))")
lines.append("")
lines.append("#endif")
open(os.path.join(USER, "ty_popup_tables.h"), "w", encoding="utf-8", newline="").write("\n".join(lines) + "\n")
print("popups:", len(popups), " popup rows:", len(rows))