# projects/

Each UI project lives in its own folder and has the same layout, whether it was
created by an agent through MCP or by hand in EEZ Studio:

```
projects/<name>/
  <name>.eez-project    design file (pages, widgets, styles) - edit in Studio
  project.json          neutral IR v1 - the single source of truth
  ui/                   generated LVGL C (screens/widgets, images, fonts)
  mvp/                  generated MVP C (commands, edges, model, view)
  user/                 the only hand-written code (generator never overwrites)
  shots/                visual verification artifacts (regenerate, not source):
    reference/<page>.png  reference: HTML mockup render or supplied artwork
    canvas/<page>.png     editor canvas PNG (1:1, from capture_editor_canvas)
    sdl/<page>.png        exact frames rendered by the simulator (SNAP)
    diff/<page>.json      comparison report + <page>.diff.png preview
```

Three ways to create one:

- MCP, declarative: `create_project_from_layout` with one layout document
- MCP, per widget: `create_project` → `create_page` → `create_widget` → `export_mvp`
- Studio: **New project** wizard (defaults to LVGL 9.3.0), design on the
  canvas, then **Export MVP C** in the toolbar

Every path writes the same project skeleton and runs the same export
(`exportMvpFromStudio`), so the resulting IR/C is identical. For a pixel check,
render exact frames with `python -m core.cli frames <name>` and compare them
against `shots/reference` with `python -m core.cli pixel-compare <name>`
(see MCP-GUIDE.md §5.1).