"""Project layout: where the design, workflow and generated artifacts live.

The layout is intentionally fixed so an agent (or a human) never has to guess:

    <project>/.aiui/workflow.json
    <project>/design/prototype.spec.json
    <project>/design/prototype.html
    <project>/design/approved/...
    <project>/contract/contract.json
    <project>/ui/ui.ir.json
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import PROTO_VERSION
from .errors import AIUIError
from .jsonio import read_json, write_json

#: Root of the workspace/component (middleware/generator/aiui -> ... -> root).
COMPONENT_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Project:
    root: Path

    @classmethod
    def at(cls, path: str | Path | None) -> "Project":
        root = Path(path or ".").expanduser().resolve()
        if not root.exists():
            raise AIUIError(
                "E_NO_PROJECT",
                f"project directory does not exist: {root}",
                "pass --project <dir> pointing at an existing project",
            )
        return cls(root)

    # -- directories -----------------------------------------------------
    @property
    def aiui_dir(self) -> Path:
        return self.root / ".aiui"

    @property
    def design_dir(self) -> Path:
        return self.root / "design"

    @property
    def assets_dir(self) -> Path:
        return self.design_dir / "assets"

    @property
    def shots_dir(self) -> Path:
        return self.design_dir / "shots"

    @property
    def approved_dir(self) -> Path:
        return self.design_dir / "approved"

    # -- files -----------------------------------------------------------
    @property
    def spec_path(self) -> Path:
        return self.design_dir / "prototype.spec.json"

    @property
    def html_path(self) -> Path:
        return self.design_dir / "prototype.html"

    @property
    def brief_path(self) -> Path:
        return self.design_dir / "brief.md"

    @property
    def evidence_path(self) -> Path:
        return self.design_dir / "evidence.json"

    @property
    def workflow_path(self) -> Path:
        return self.aiui_dir / "workflow.json"

    @property
    def approved_spec_path(self) -> Path:
        return self.approved_dir / "prototype.spec.json"

    @property
    def approved_html_path(self) -> Path:
        return self.approved_dir / "prototype.html"

    @property
    def approval_path(self) -> Path:
        return self.approved_dir / "approval.json"

    @property
    def contract_path(self) -> Path:
        return self.root / "contract" / "contract.json"

    @property
    def ir_path(self) -> Path:
        return self.root / "ui" / "ui.ir.json"

    # -- helpers ---------------------------------------------------------
    def ensure_layout(self) -> None:
        for d in (
            self.aiui_dir,
            self.design_dir,
            self.assets_dir,
            self.shots_dir,
            self.approved_dir,
            self.root / "contract",
            self.root / "ui",
        ):
            d.mkdir(parents=True, exist_ok=True)

    def rel(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.root.resolve()))
        except ValueError:
            return str(path)

    def load_spec(self) -> dict:
        return read_json(self.spec_path, what="prototype spec")

    def load_approved_spec(self) -> dict:
        if not self.approved_spec_path.is_file():
            raise AIUIError(
                "E_NOT_APPROVED",
                "no approved prototype found",
                "run `aiui design approve` after the user explicitly confirms the prototype",
                exit_code=1,
            )
        return read_json(self.approved_spec_path, what="approved prototype spec")

    def new_spec(self, *, name: str, width: int, height: int, input_mode: str, language: str, input_confirmed: bool = False) -> dict:
        input_answer = input_mode if input_confirmed else None
        return {
            "proto_version": PROTO_VERSION,
            "meta": {
                "name": name,
                "display": {"width": width, "height": height, "color_depth": 16},
                "input": input_mode,
                "touch": {"tap": True, "long_press": False, "swipe": False, "multi_touch": False},
                "language": language,
                "lvgl_target": "9.5.0",
            },
            "theme": {
                "colors": {
                    "bg": "#F5F1E8",
                    "surface": "#FFFFFF",
                    "ink": "#25211C",
                    "muted": "#8D8579",
                    "accent": "#E96B3A",
                    "accent_ink": "#FFFFFF",
                },
                "fonts": {
                    "title": {"family": "Noto Sans", "size": 40, "weight": 600},
                    "body": {"family": "Noto Sans", "size": 18, "weight": 400},
                    "caption": {"family": "Noto Sans", "size": 14, "weight": 400},
                },
                "radius": {"card": 16, "pill": 999},
                "space": {"xs": 4, "sm": 8, "md": 16, "lg": 24},
            },
            "assets": [],
            "subjects": [],
            "commands": [],
            "events": [],
            "screens": [
                {
                    "id": "main",
                    "root": {
                        "id": "main_root",
                        "type": "obj",
                        "style": {"bg_color": "bg"},
                        "layout": {"type": "abs", "pos": [0, 0], "size": [width, height]},
                        "children": [],
                    },
                }
            ],
            "nav": [],
            "rules": [],
            "scenarios": [],
            "shots": [{"name": "main_idle", "screen": "main", "set": {}}],
            "open_questions": [
                {
                    "id": "q_input",
                    "severity": "blocking",
                    "status": "answered" if input_answer else "open",
                    "question": "输入方式？触摸（单击/长按/滑动/多点）还是编码器/按键？",
                    "options": ["touch: tap only", "touch: tap+long_press", "touch: tap+swipe", "encoder", "keys"],
                    **({"answer": input_answer} if input_answer else {}),
                }
            ],
        }

    def write_workflow(self, data: dict) -> None:
        write_json(self.workflow_path, data)
