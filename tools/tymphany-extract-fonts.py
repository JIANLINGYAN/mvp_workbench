"""Extract the two TTFs embedded in the reference HTML.

The prototype inlines Montserrat 600 (used for the nav/row "▸" symbol) and
Titillium Web 600 (every other string). They are the exact faces the reference
was drawn with, so converting those bytes is the only way to match its text.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "projects/TymphanyPA/shots/reference-src/ref-original.html"
OUT = ROOT / "projects/TymphanyPA/assets/fonts"

html = SRC.read_text(encoding="utf-8")
faces = re.findall(
    r"@font-face\s*\{(.*?)\}", html, re.S
)
print("font-face blocks:", len(faces))
for face in faces:
    family = re.search(r"font-family:\s*'([^']+)'", face)
    weight = re.search(r"font-weight:\s*(\d+)", face)
    data = re.search(r"base64,([A-Za-z0-9+/=]+)", face)
    if not data:
        continue
    name = (family.group(1) if family else "unknown").replace(" ", "")
    weight_s = weight.group(1) if weight else "400"
    blob = base64.b64decode(data.group(1))
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"{name}-{weight_s}.ttf"
    target.write_bytes(blob)
    print(f"{name} {weight_s}: {len(blob)} bytes -> {target}")