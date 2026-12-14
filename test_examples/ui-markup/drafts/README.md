# ui-markup drafts — evidence → AIUI-UI-MARKUP v1 fixtures

These fixtures cover the *input importer → draft* step of the design loop
(`middleware/generator/aiui/ui_draft.py`).  Each case is a tiny project tree::

    <case>/
      expected.json          expected validity / diagnostics / screens
      project/design/...     a project copy with design/evidence.json + inputs

The test (`middleware/tests/python/test_ui_draft.py`) copies ``project/`` into a
temporary directory, calls ``draft_from_evidence(Project.at(tmp))`` and checks:

* the returned markup compiles through workstream A's
  ``ui_markup.compile_markup`` with no errors (or the expected ``UIxxx`` codes);
* the emitted screens/sources match ``expected.json``;
* the draft-level ``DRAFTxxx`` issues match (e.g. unsupported input kinds);
* the output is byte-identical when generated twice and contains no absolute
  temp paths / timestamps.

Cases:

| case | input | draft |
|---|---|---|
| `image-note` | reference PNG (generated at test time) + design notes | placeholder screen with labels, comments and TODO questions |
| `lvgl-c` | SquareLine-style C export (`.c`) | two screens through the existing LVGL C importer + placeholder commands/binds/events/rules |
| `html` | foreign HTML mock-up | one basic screen seeded from visible text + review questions |
| `unknown` | unclassified `.xyz` file | compiling fallback skeleton + `DRAFT004` (diagnostic, not an exception) |

No binary assets are committed: the image case writes a 1×1/64×64 PNG at test
time.  ``expected.json`` warning lists are the distinct compiler warning codes
(e.g. ``SP010`` for flex children without layout, ``GATE001`` for open blocking
questions) — warnings are allowed, errors are not.
