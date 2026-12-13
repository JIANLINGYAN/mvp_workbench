"""Panel UX checks derived from the generated interaction descriptors."""

from __future__ import annotations

from typing import Any

from .extract import build_panel


def audit(spec: dict[str, Any]) -> dict[str, Any]:
    panel = build_panel(spec, [])
    controls = panel.get("controls") or []
    issues: list[dict[str, str]] = []
    seen: set[str] = set()
    primaries: dict[str, int] = {}
    for c in controls:
        cid = c.get("id")
        if cid in seen:
            issues.append({"severity": "error", "code": "P001", "message": f"duplicate panel control id {cid!r}"})
        seen.add(cid)
        label = c.get("label") or ""
        if c.get("kind") in ("command", "event") and not label:
            issues.append({"severity": "warning", "code": "P002", "message": f"{cid}: missing human label"})
        if c.get("kind") == "subject" and c.get("control") == "slider":
            if c.get("min") is None or c.get("max") is None:
                issues.append({"severity": "warning", "code": "P003", "message": f"{cid}: slider needs min/max"})
        if any(ord(ch) > 127 for ch in label):
            issues.append({"severity": "warning", "code": "P004", "message": f"{cid}: non-ASCII label needs a CJK font in the native review app"})
        if c.get("primary"):
            primaries[c.get("screen", "global")] = primaries.get(c.get("screen", "global"), 0) + 1
    for screen in panel.get("screens") or []:
        if primaries.get(screen.get("id"), 0) == 0:
            issues.append({"severity": "warning", "code": "P005", "message": f"screen {screen.get('id')}: no primary control; humans may not know what to try first"})
    errors = [x for x in issues if x["severity"] == "error"]
    return {"ok": not errors, "issues": issues, "controls": len(controls), "checklist": len(panel.get("checklist") or [])}
