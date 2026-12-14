"""Lead integration: `aiui live` routes to the real data-driven session.

Workstream G implemented the CLI against E's console; workstream D added the
real data-driven sandbox behind `aiui.live`. This test pins the routing so a
markup project with `--sim real/auto` uses the real session while legacy/stub
projects keep the old transport.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import cli  # noqa: E402
from aiui.paths import Project  # noqa: E402

MINIMAL = '<ui version="1" lvgl="9.5.0" name="t" width="240" height="240" color-depth="16" input="touch"><screens><screen id="home"><col><label id="x" text="hi"/></col></screen></screens></ui>'


def _project(tmp: str, with_markup: bool = True) -> Path:
    root = Path(tmp)
    (root / "design").mkdir(parents=True, exist_ok=True)
    if with_markup:
        (root / "design" / "app.ui.xml").write_text(MINIMAL, encoding="utf-8")
    return root


def _args(root: Path, *, sim: str, json_mode: bool = False, markup: str | None = None) -> argparse.Namespace:
    return argparse.Namespace(
        project=str(root),
        host="127.0.0.1",
        port=8787,
        sim=sim,
        markup=markup,
        allow_remote=False,
        open=False,
        receipt_timeout=30,
        trace=[],
        json=json_mode,
    )


class TestLiveCliRouting(unittest.TestCase):
    def test_real_sim_with_markup_uses_data_driven_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _project(tmp)
            calls: list[dict] = []

            def fake_serve(project, **kwargs):
                calls.append({"project": project, **kwargs})
                return 0

            with mock.patch("aiui.live.serve", side_effect=fake_serve):
                rc = cli.cmd_live_start(_args(root, sim="real"))
            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["project"], root)
            self.assertEqual(calls[0]["markup_path"], (root / "design" / "app.ui.xml").resolve())

    def test_auto_with_markup_uses_data_driven_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _project(tmp)
            with mock.patch("aiui.live.serve", return_value=0) as serve:
                rc = cli.cmd_live_start(_args(root, sim="auto"))
            self.assertEqual(rc, 0)
            serve.assert_called_once()

    def test_stub_without_markup_uses_legacy_console(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _project(tmp, with_markup=False)
            with mock.patch("middleware.tooling.devpanel.server.serve_live", return_value=0) as serve:
                rc = cli.cmd_live_start(_args(root, sim="stub"))
            self.assertEqual(rc, 0)
            serve.assert_called_once()
            self.assertEqual(serve.call_args.kwargs["sim"], "stub")

    def test_markup_resolution_prefers_explicit_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _project(tmp)
            explicit = root / "design" / "custom.ui.xml"
            explicit.write_text(MINIMAL, encoding="utf-8")
            project = Project.at(root)
            self.assertEqual(cli._live_markup_path(project, str(explicit)), explicit.resolve())
            self.assertEqual(cli._live_markup_path(project, None), (root / "design" / "app.ui.xml").resolve())

    def test_no_markup_resolves_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _project(tmp, with_markup=False)
            self.assertIsNone(cli._live_markup_path(Project.at(root), None))


if __name__ == "__main__":
    unittest.main()
