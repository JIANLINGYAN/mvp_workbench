# projects/

Each UI project lives in its own folder and has the same layout, whether it was
created by an agent through MCP or by hand in EEZ Studio:

```
projects/<name>/
  <name>.eez-project    design file (pages, widgets, styles) - edit in Studio
  project.json          neutral IR v1 - the single source of truth
  ui/                   generated LVGL C (screens/widgets)
  mvp/                  generated MVP C (commands, edges, model, view)
  .eez-mvp/             io.json side-car (inputs/outputs/bindings, optional)
```

Two ways to create one:

- MCP: `create_project` → `create_page` → `create_widget` → `export_mvp`
- Studio: **New project** wizard (defaults to LVGL 9.3.0), design on the
  canvas, then **Export MVP C** in the toolbar

Both paths write the same project skeleton and run the same export
(`exportMvpFromStudio`), so the resulting IR/C is identical.

`engine/ui_import/.active_project` holds the active project folder name; the
CMake build (`core.cli build`) uses it. It is empty in a fresh checkout.
