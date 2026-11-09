"""AIDOGUI Designer export -> neutral IR (L1).

The source is a plain LVGL C tree (``ui.h`` / ``aidogui_objects.h`` /
``screens/ui_*.c`` / ``events/aido_event_*.c``). This adapter is the ONLY place
that knows that format. It reads the tree, never writes to it, and produces a
source-agnostic ``IRProject``.

Parsing is regex-based on purpose: the export has no design-time project file,
only generated C. Keeping that regex here means the generator and everything
below L2 never see AIDOGUI-specific naming again.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from core.ir.model import (
    Binding,
    Command,
    Flow,
    IRProject,
    Screen,
    SourceInfo,
    Widget,
    normalize_widget_class,
    now_iso,
)

from .base import SourceAdapter

_BTN_ALIASES = {
    "over": "DIE",   # Snake game-over button historically APP_CMD_DIE
    "menu": "HOME",  # pause.btn_menu -> HOME
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def btn_to_cmd(btn_field: str) -> str:
    name = btn_field[4:] if btn_field.startswith("btn_") else btn_field
    key = name.lower()
    if key in _BTN_ALIASES:
        return _BTN_ALIASES[key]
    return re.sub(r"[^A-Za-z0-9]+", "_", name).upper()


def policy_for(from_s: str, to_s: str) -> str:
    """Heuristic: an overlay-style pause page keeps its underlay alive."""
    if "pause" in to_s.lower() and from_s.lower() != to_s.lower() and \
            from_s.lower() not in ("pause",):
        return "HIDE"
    return "DEL"


@dataclass
class _RawEdge:
    from_screen: str
    cmd: str
    to_screen: str
    policy: str
    btn: str = ""


@dataclass
class _RawBind:
    screen: str
    btn: str
    cmd: str


@dataclass
class _RawScan:
    screens: list[str] = field(default_factory=list)
    bootstrap: str = ""
    widgets: dict[str, list[str]] = field(default_factory=dict)
    widget_info: dict[str, dict[str, dict]] = field(default_factory=dict)
    edges: list[_RawEdge] = field(default_factory=list)
    binds: list[_RawBind] = field(default_factory=list)


class AIDOGUIAdapter(SourceAdapter):
    name = "aidogui"

    # -- SourceAdapter -----------------------------------------------------
    def detect(self, path: Path) -> bool:
        p = Path(path)
        return (p / "ui.h").is_file() and (
            (p / "aidogui_objects.h").is_file() or (p / "screens").is_dir()
        )

    def convert(self, path: Path, project_name: str) -> IRProject:
        src = Path(path).resolve()
        if not self.detect(src):
            raise ValueError(
                f"not an AIDOGUI export (need ui.h + aidogui_objects.h/screens/): {src}"
            )
        raw = self._scan(src)
        if not raw.screens:
            raise ValueError(f"no screens found in {src}")

        display = self._display(src)
        info = SourceInfo(
            tool="aidogui",
            path=str(src),
            imported_at=now_iso(),
            lvgl_version=self._lvgl_version(src),
            color_depth=self._color_depth(src, display.get("color_depth", 16)),
            checksum=self._checksum(src),
        )

        screens = [self._build_screen(s, raw) for s in raw.screens]
        commands = self._commands(raw)
        bindings = [
            Binding(screen=b.screen, widget=b.btn, command=b.cmd)
            for b in raw.binds
        ]
        flows = [
            Flow(from_screen=e.from_screen, on=e.cmd, to=e.to_screen,
                 policy=e.policy, widget=e.btn, origin="aidogui")
            for e in raw.edges
        ]

        return IRProject(
            project=project_name,
            source=info,
            display=display,
            screens=screens,
            commands=commands,
            bindings=bindings,
            flows=flows,
            notes="Imported from AIDOGUI export. Fine-tune widgets in the workbench.",
        )

    # -- scanning ----------------------------------------------------------
    def _scan(self, src: Path) -> _RawScan:
        out = _RawScan()
        out.screens, out.bootstrap = self._scan_screens(src)
        out.widgets = self._scan_widgets(src, out.screens)
        out.widget_info = self._scan_widget_info(src, out.screens)
        out.edges, out.binds = self._scan_edges(src, out.screens)

        screen_set = set(out.screens)
        out.edges = [e for e in out.edges
                     if e.from_screen in screen_set and e.to_screen in screen_set]
        out.binds = [b for b in out.binds if b.screen in screen_set]

        # Normalize handler-derived widget names against the REAL objects struct.
        wset = {s: set(ws) | {"root"} for s, ws in out.widgets.items()}
        fixed: list[_RawBind] = []
        btn_map: dict[tuple[str, str], str] = {}
        for b in out.binds:
            real = self._resolve_btn_field(b.btn, wset.get(b.screen, set()))
            if real is None:
                continue
            btn_map[(b.screen, b.cmd)] = real
            fixed.append(_RawBind(screen=b.screen, btn=real, cmd=b.cmd))
        for e in out.edges:
            e.btn = btn_map.get((e.from_screen, e.cmd), e.btn)
        out.binds = fixed
        if not out.bootstrap and out.screens:
            out.bootstrap = out.screens[0]
        return out

    @staticmethod
    def _scan_screens(src: Path) -> tuple[list[str], str]:
        screens: list[str] = []
        bootstrap = ""
        for m in re.finditer(r'#include\s+"screens/ui_(\w+)\.h"', _read(src / "ui.h")):
            if m.group(1) not in screens:
                screens.append(m.group(1))
            if not bootstrap:
                bootstrap = m.group(1)
        if not screens:
            for p in sorted((src / "screens").glob("ui_*.h")):
                screens.append(p.stem[3:] if p.stem.startswith("ui_") else p.stem)
            if screens:
                bootstrap = screens[0]
        return screens, bootstrap

    @staticmethod
    def _scan_widgets(src: Path, screens: list[str]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {s: [] for s in screens}
        text = _read(src / "aidogui_objects.h")
        for m in re.finditer(
            r"typedef\s+struct\s*\{(.*?)\}\s*aidogui_(\w+)_objects_t\s*;",
            text, re.DOTALL,
        ):
            body, screen = m.group(1), m.group(2)
            out.setdefault(screen, [])
            for wm in re.finditer(r"lv_obj_t\s*\*\s*(\w+)\s*;", body):
                if wm.group(1) not in out[screen]:
                    out[screen].append(wm.group(1))
        return out

    @staticmethod
    def _scan_widget_info(src: Path, screens: list[str]) -> dict[str, dict[str, dict]]:
        out: dict[str, dict[str, dict]] = {s: {} for s in screens}
        for s in screens:
            text = _read(src / "screens" / f"ui_{s}.c")
            if not text:
                continue
            bucket = out[s]
            for m in re.finditer(
                r"aidogui_ui\.(\w+)\.(\w+)\s*=\s*lv_(\w+)_create\s*\(\s*([^;\n]*?)\)",
                text,
            ):
                scr, name, cls, args = m.groups()
                if scr not in out or name in out[scr]:
                    continue
                pm = re.search(r"aidogui_ui\.\w+\.(\w+)", args)
                bucket[name] = {"cls": cls, "parent": pm.group(1) if pm else "root"}
            for m in re.finditer(
                r'lv_label_set_text\s*\(\s*aidogui_ui\.(\w+)\.(\w+)\s*,\s*"((?:[^"\\]|\\.)*)"\s*\)',
                text,
            ):
                scr, name, txt = m.groups()
                if scr not in out:
                    continue
                out[scr].setdefault(name, {"cls": "label", "parent": "root"})["text"] = txt
            for m in re.finditer(
                r"lv_obj_set_size\(aidogui_ui\.(\w+)\.(\w+),\s*(-?\d+),\s*(-?\d+)\)", text
            ):
                scr, name, w, h = m.groups()
                if scr in out and name in out[scr]:
                    out[scr][name]["w"], out[scr][name]["h"] = int(w), int(h)
            for what in ("width", "height"):
                key = "w" if what == "width" else "h"
                for m in re.finditer(
                    rf"lv_obj_set_{what}\(aidogui_ui\.(\w+)\.(\w+),\s*(-?\d+)\)", text
                ):
                    scr, name, val = m.groups()
                    if scr in out and name in out[scr]:
                        out[scr][name][key] = int(val)
            for m in re.finditer(
                r"lv_obj_set_style_radius\(aidogui_ui\.(\w+)\.(\w+),\s*LV_RADIUS_CIRCLE", text
            ):
                scr, name = m.groups()
                if scr in out and name in out[scr]:
                    out[scr][name]["radius"] = 0xFFFF
            for m in re.finditer(
                r"lv_obj_set_align\(aidogui_ui\.(\w+)\.(\w+),\s*LV_ALIGN_(\w+)\)", text
            ):
                scr, name, al = m.groups()
                if scr in out and name in out[scr]:
                    out[scr][name]["align"] = al
            for axis in ("x", "y"):
                for m in re.finditer(
                    rf"lv_obj_set_{axis}\(aidogui_ui\.(\w+)\.(\w+),\s*(-?\d+)\)", text
                ):
                    scr, name, val = m.groups()
                    if scr in out and name in out[scr]:
                        out[scr][name][axis] = int(val)
            for m in re.finditer(
                r"lv_obj_align\(aidogui_ui\.(\w+)\.(\w+),\s*LV_ALIGN_(\w+),\s*(-?\d+),\s*(-?\d+)\)",
                text,
            ):
                scr, name, al, x, y = m.groups()
                if scr in out and name in out[scr]:
                    out[scr][name].update(align=al, x=int(x), y=int(y))
        return out

    @staticmethod
    def _scan_edges(src: Path, screens: list[str]) -> tuple[list[_RawEdge], list[_RawBind]]:
        edges: list[_RawEdge] = []
        binds: list[_RawBind] = []
        seen_edge: set[tuple[str, str, str]] = set()
        seen_bind: set[tuple[str, str, str]] = set()
        events_dir = src / "events"
        if not events_dir.is_dir():
            return edges, binds

        for path in sorted(events_dir.glob("aido_event_*.c")):
            from_screen = path.stem[len("aido_event_"):]
            text = _read(path)
            reg_map: dict[str, tuple[str, str]] = {}
            for rm in re.finditer(
                r"lv_obj_add_event_cb\s*\(\s*ui->(\w+)\.(\w+)\s*,\s*(\w+)\s*,", text
            ):
                reg_map[rm.group(3)] = (rm.group(1), rm.group(2))

            for hm in re.finditer(
                r"static\s+void\s+(\w+)_event_handler\s*\([^)]*\)\s*\{(.*?)^\}",
                text, re.DOTALL | re.MULTILINE,
            ):
                handler_name, body = hm.group(1), hm.group(2)
                if "LV_EVENT_CLICKED" not in body and "ui_" not in body:
                    continue
                targets: list[str] = []
                targets += re.findall(r"ui_(\w+)_screen_init\s*\(", body)
                targets += re.findall(r"_ui_screen_change\s*\(\s*&ui->(\w+)\.root", body)
                uniq = list(dict.fromkeys(targets))
                if not uniq:
                    continue
                to_screen = uniq[0]

                btn_field = handler_name
                reg = reg_map.get(handler_name + "_event_handler") or reg_map.get(handler_name)
                if reg and reg[0] == from_screen:
                    btn_field = reg[1]
                elif not btn_field.startswith("btn_"):
                    btn_field = "btn_" + handler_name

                cmd = btn_to_cmd(handler_name if handler_name.startswith("btn_")
                                 else "btn_" + handler_name)
                key = (from_screen, cmd, to_screen)
                if key not in seen_edge:
                    seen_edge.add(key)
                    edges.append(_RawEdge(from_screen, cmd, to_screen,
                                          policy_for(from_screen, to_screen), btn_field))
                bkey = (from_screen, btn_field, cmd)
                if bkey not in seen_bind:
                    seen_bind.add(bkey)
                    binds.append(_RawBind(from_screen, btn_field, cmd))
        return edges, binds

    @staticmethod
    def _resolve_btn_field(btn_field: str, available: set[str]) -> str | None:
        if btn_field in available:
            return btn_field
        stem = btn_field[4:] if btn_field.startswith("btn_") else btn_field
        for cand in (stem, "btn_" + stem):
            if cand in available:
                return cand
        if stem:
            for w in available:
                if stem in w:
                    return w
        if "root" in available:
            return "root"
        return None

    # -- metadata ----------------------------------------------------------
    @staticmethod
    def _display(src: Path) -> dict:
        text = _read(src / "ui.h")
        w = re.search(r"#define\s+SCREEN_WIDTH\s+(\d+)", text)
        h = re.search(r"#define\s+SCREEN_HEIGHT\s+(\d+)", text)
        return {
            "width": int(w.group(1)) if w else 320,
            "height": int(h.group(1)) if h else 280,
            "color_depth": AIDOGUIAdapter._color_depth(src, 16),
        }

    @staticmethod
    def _color_depth(src: Path, default: int = 16) -> int:
        for p in (src / "ui.c", src / "ui.h"):
            m = re.search(r"LV_COLOR_DEPTH\s*!=\s*(\d+)", _read(p))
            if m:
                return int(m.group(1))
        return default

    @staticmethod
    def _lvgl_version(src: Path) -> str:
        best = ""
        for p in list(src.rglob("*.c"))[:80] + list(src.rglob("*.h"))[:80]:
            m = re.search(r"!LV_VERSION_CHECK\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", _read(p))
            if m:
                v = ".".join(m.groups())
                if v > best:
                    best = v
        return best

    @staticmethod
    def _checksum(src: Path) -> str:
        manifest = src / ".aidogui-export.json"
        if manifest.is_file():
            return hashlib.sha256(manifest.read_bytes()).hexdigest()[:16]
        h = hashlib.sha256()
        for p in sorted(src.rglob("*")):
            if p.is_file() and p.suffix in {".c", ".h", ".json"}:
                h.update(str(p.relative_to(src)).encode("utf-8"))
                h.update(str(p.stat().st_size).encode("ascii"))
        return h.hexdigest()[:16]

    # -- IR assembly -------------------------------------------------------
    @staticmethod
    def _commands(raw: _RawScan) -> list[Command]:
        ids: list[str] = []
        for e in raw.edges:
            if e.cmd not in ids:
                ids.append(e.cmd)
        for b in raw.binds:
            if b.cmd not in ids:
                ids.append(b.cmd)
        return [Command(id=c, label=c.replace("_", " ").title(), origin="aidogui")
                for c in ids]

    @staticmethod
    def _build_screen(sid: str, raw: _RawScan) -> Screen:
        info = raw.widget_info.get(sid, {})
        widgets: list[Widget] = []
        for wid in ["root", *[w for w in raw.widgets.get(sid, []) if w != "root"]]:
            meta = info.get(wid, {})
            cls = normalize_widget_class(meta.get("cls", "root" if wid == "root" else "obj"))
            props: dict = {}
            for key in ("text", "x", "y", "w", "h", "align", "radius"):
                if key in meta and meta[key] is not None:
                    val = meta[key]
                    if key in {"x", "y", "w", "h", "radius"} and not isinstance(val, (int, float)):
                        continue
                    props[key] = val
            widgets.append(Widget(
                id=wid,
                type=cls,
                parent=str(meta.get("parent") or "root"),
                label=str(props.get("text") or wid),
                props=dict(props),
                source_props=dict(props),
            ))
        return Screen(id=sid, title=sid.replace("_", " ").title(),
                      bootstrap=(sid == raw.bootstrap), widgets=widgets)
