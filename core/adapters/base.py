"""Adapter contract (L1): every UI source tool converts into the neutral IR.

Rules:
  * An adapter only reads its source tree. It never writes to it.
  * An adapter never emits C, never reads GUI state, never touches other projects.
  * Adding a new tool (GUI Guider, a web editor, an MCP designer) means adding
    one adapter. Nothing below L2 changes.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from core.ir.model import IRProject


class SourceAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def detect(self, path: Path) -> bool:
        """Return True when ``path`` looks like this tool's exported project."""

    @abstractmethod
    def convert(self, path: Path, project_name: str) -> IRProject:
        """Parse the source tree and return a complete, validated IRProject."""

    def convert_checked(self, path: Path, project_name: str) -> IRProject:
        ir = self.convert(path, project_name)
        errors = ir.validate()
        if errors:
            raise ValueError("adapter produced invalid IR:\n  - " + "\n  - ".join(errors))
        return ir


class UnsupportedSourceError(RuntimeError):
    pass


def adapter_for(tool: str) -> type[SourceAdapter]:
    """Lazy registry lookup, so adding an adapter never touches this module."""
    if tool == "aidogui":
        from .aidogui import AIDOGUIAdapter
        return AIDOGUIAdapter
    if tool == "guider":
        from .guider import GuiGuiderAdapter
        return GuiGuiderAdapter
    raise UnsupportedSourceError(f"no adapter registered for tool '{tool}'")


def detect_tool(path: Path) -> str | None:
    """Auto-detect the source tool from an export directory."""
    from .aidogui import AIDOGUIAdapter
    from .guider import GuiGuiderAdapter
    for adapter_cls in (AIDOGUIAdapter, GuiGuiderAdapter):
        if adapter_cls().detect(Path(path)):
            return adapter_cls.name
    return None
