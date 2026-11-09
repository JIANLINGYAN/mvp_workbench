"""GUI Guider adapter — interface placeholder only (this round implements AIDOGUI).

Kept as a real class (not a TODO comment) so the conversion layer's extension
point is compiled and tested. See ARCHITECTURE.md §1.1.
"""

from __future__ import annotations

from pathlib import Path

from core.ir.model import IRProject

from .base import UnsupportedSourceError


class GuiGuiderAdapter:
    """Not implemented in v1. ``detect`` is deliberately conservative: it only
    recognises GUI Guider's ``generated/`` layout and never claims an AIDOGUI
    export, so auto-detection stays unambiguous.
    """

    name = "guider"

    def detect(self, path: Path) -> bool:
        p = Path(path)
        return (p / "generated").is_dir() and (p / "generated" / "gui_guider.h").is_file()

    def convert(self, path: Path, project_name: str) -> IRProject:
        raise UnsupportedSourceError(
            "GUI Guider conversion is not implemented in this round. "
            "The IR + generator are source-agnostic; add scan logic here later."
        )
