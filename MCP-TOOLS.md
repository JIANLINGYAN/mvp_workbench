# MCP 工具面（eez-mvp）

> 自动生成自 `eez-studio/packages/mvp-bridge/mcp-server.ts`（脚本：`eez-studio/tools/gen_mcp_tools.mjs`）。改动工具后请重新生成。

共 **58** 个工具，分 7 组：读设计 / 改设计文件 / 改 IR（架构） / 导出与仿真 / 验证（状态 + 像素） / 声明式布局（XML） / IO 驱动。

## 读设计

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `kernel_info` | Locate the architecture-first Python kernel (IR/generator/SDL build) used for MVP export. | — |
| `list_projects` | Find EEZ Studio LVGL projects (*.eez-project) under a root folder. | `root` |
| `get_project` | Summarize an EEZ project: display, pages, widgets, actions, variables and flow node counts. | `path` |
| `get_page` | List LVGL widgets of one page with their editable properties. | `path` |
| `get_flow` | Read EEZ Flow nodes and connection lines (design-time graph). | `path` |
| `get_io_contract` | Read the side-car IO contract and test scenarios of a project. | `path` |
| `get_mvp_ir` | Read the neutral IR v1 project.json generated for this EEZ project. | `path` |
| `get_architecture` | Describe the generated MVP C architecture: layers, dependency rule, files and which ones are user-owned. | `name` |
| `describe_mvp_architecture` | Explain the MVP architecture implied by the neutral IR: screens, commands, navigation edges and the Model fields exposed to other code. | — |
| `list_io_devices` | List simulated hardware devices (button/encoder/switch/slider/sensor), their events and the CMD/SET lines they emit. AI agents use this to learn what can be injected into the UI. | `path` |
| `get_io_panel` | Lay IO points out as widget-like controls (coordinates, labels, protocol lines) for a visual IO panel. | `path` |
| `get_widget` | Read one widget: its geometry/text, its effective local styles and its children. Use it to check what an edit actually did. | `path`, `page`, `widget` |
| `list_bitmaps` | List the bitmaps of a design file with their size. | `path` |

## 改设计文件

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `create_project` | Create a new, empty LVGL .eez-project with one page, so a screen can be built from nothing (no template project needed). Defaults to LVGL 9.3.0, the same skeleton the Studio wizard writes. Fails if the file already exists. | `path` |
| `create_page` | Add a page (an LVGLScreenWidget) to an .eez-project. A page becomes one IR screen and one generated LVGL screen. | `path`, `name` |
| `delete_page` | Remove a page and everything on it from the design file. | `path`, `page` |
| `create_widget` | Add a widget to a page. type is label / obj / button / image / slider / arc / bar / switch / checkbox / dropdown / roller / chart / textarea / led. x,y,w,h are in screen pixels. Use styles (LVGL property names) for font/colour/border. | `path`, `page`, `type` |
| `delete_widget` | Remove one widget from a page. | `path`, `page`, `widget` |
| `set_widget_props` | Fine-tune one LVGL widget. props is a JSON object with keys such as x, y, w, h, text, visible, long_mode, image, and arc fields (min, max, value, bg_start_angle, bg_end_angle, bg_angles, rotation, knob). For colours/fonts/borders use set_widget_style. | `path`, `page`, `widget`, `props` |
| `set_widget_style` | Merge visual style properties into one widget (LVGL names: text_font, text_color, text_align, bg_color, bg_opa, border_width, border_color, radius, pad_*). part is MAIN / INDICATOR / KNOB / ...; state is DEFAULT / PRESSED / FOCUSED / CHECKED / DISABLED. | `path`, `page`, `widget`, `styles` |
| `set_screen_style` | Merge style properties into a page's root (background colour, padding, border). Use this instead of a full-screen object when the page itself is the background. | `path`, `page`, `styles` |
| `reorder_widget` | Change a widget's sibling order. LVGL draws later siblings on top, so "front" brings it above its siblings and "back" sends it behind them. | `path`, `page`, `widget` |
| `create_bitmap` | Add a bitmap to the design file. Pass png as a data:image/png;base64 URL, or file as a path to a PNG. The export converts it to an LVGL C array; an image widget then refers to it by name. | `path`, `name` |
| `delete_bitmap` | Remove a bitmap from the design file. | `path`, `name` |
| `import_font` | Convert a TTF into LVGL C fonts for the project (lv_font_conv, the copy EEZ ships) and return the font names to use in styles/layout. Use it when the reference uses its own typeface: an unknown text_font becomes an IR kind=file font and the generator links ui/fonts/ui_font_<FAMILY>_<size>.c. Default coverage is printable ASCII plus degree/em-dash/bullet. | `ttf` |
| `set_io_contract` | Write the side-car <project>.io.json. contract is a JSON document with version 1, id, inputs[] and outputs[]. | `path`, `contract` |
| `add_io_device` | Add a virtual peripheral. device is a JSON object {id, kind, label, field?, events:[{id, command? \| set:{field,value?}}]}. | `path`, `device` |

## 改 IR（架构）

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `add_mvp_command` | Declare a UI command in the IR (regenerates app_cmd.h and the presenter hook). | `id` |
| `add_navigation` | Define a page scheduling edge: on <command> from <from> go to <to>. Writes the IR edge (app_edges.c) and mirrors it into EEZ Flow (InputAction -> changeScreen) so Studio's Flow tab shows the graph. | `from`, `on`, `to` |
| `bind_widget_event` | Connect a UI widget event (e.g. a button click) to an IR command. Combined with add_navigation this closes the loop: widget -> command -> presenter -> screen change. Regenerates view_bind.c. | `screen`, `widget`, `command` |
| `expose_model_field` | Expose a Model field to the rest of the C code (regenerates app_model.h). Use this to make the M layer contract explicit. | `field` |
| `add_mvp_flow` | Author a navigation edge in the neutral IR (screen -> command -> screen). This is what the MVP C generator emits. | `path`, `from`, `on`, `to` |
| `add_display_bind` | Bind a model field to a widget property (model -> widget). Use format/scale/offset/values to render a number the way the device shows it ("+3 dB", "620 Hz", "ON"). | `screen`, `widget`, `field` |
| `set_screen_menu` | Describe a screen as a scrollable menu: which rows it has, where the list starts, the row height, the focus/scroll/adjust model fields, the focus frame widget and what every row does (plain / nav / toggle / value). | `screen`, `menu` |

## 导出与仿真

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `export_mvp` | Export the project: design -> neutral IR -> generated pure-C MVP, and (with mode) the deliverable bundle. mode=portable writes the drop-in firmware component (mvp/ + ui/ + runtime/ + example/, no LVGL/SDL copy); mode=full writes the self-contained PC simulation bundle. Omit mode to only regenerate the IR + skeleton. | `path` |
| `run_sim` | Build the SDL simulator through the Python kernel (requires an MVP-generated ui/ tree and generated skeleton). | `path` |
| `sim_start` | Start the native SDL2 simulator (our Full Sim replacement) and optionally rebuild it first via core.cli. | — |
| `sim_send` | Send one IO line to the SDL simulator: CMD <NAME>, SET <field> <value>, GOTO <SCREEN>, SNAP <path.png>, STATE?, TAP or QUIT. | `line` |
| `sim_log` | Read SDL simulator output (STATE/ACK/ERR lines) for IO assertions. | — |
| `sim_stop` | Send QUIT to the SDL simulator and close its process. | — |

## 验证（状态 + 像素）

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `assert_state` | Assert model state on the running simulator. expect is a JSON object of STATE keys and their expected values; the call waits up to timeoutMs for the state to settle, so no fixed sleeps are needed. | `expect` |
| `capture_screenshot` | Capture the running simulator as an exact-pixel PNG: exactly SCREEN_WIDTH x SCREEN_HEIGHT, rendered by LVGL itself, no window frame or DPI scaling. Returns the image. Optional screen/screens jump to pages first; 'lines' are pipe lines (CMD/SET) applied before the shot. Also returns the current STATE. | — |
| `render_frames` | Render exact-pixel PNGs of one or more screens from the simulator (LVGL software snapshot: exactly SCREEN_WIDTH x SCREEN_HEIGHT, no window, no DPI scaling). Saves to projects/<name>/shots/sdl/<screen>.png by default and returns the frames as images. The JSON is compact: screen/path/size only, unless include_state is set (70+ frames with per-frame state is ~2 MB of context). | — |
| `compare_images` | Pixel-diff two PNGs and return a fix-oriented report: changed pixels, diff ratio, mean/max delta, diff bbox, connected regions and a coarse tile map, plus per-region colour delta and best-fit shift ('content shifted (+3,-1) px'). Writes a [reference\|current\|overlay] preview. Use it to compare a reference mockup, the editor canvas and an SDL frame. | `a`, `b` |
| `compare_screens` | Batch pixel comparison for a project. Compares projects/<name>/shots/<baseline>/<screen>.png against projects/<name>/shots/<source>/<screen>.png. baseline defaults to reference (a mockup/artwork); use { source: "canvas", baseline: "sdl" } to measure the editor-vs-SDL gap. source=sdl is the simulator, source=canvas is the editor PNG export. render=true renders fresh SDL frames first. Returns a summary plus per-screen ratios, hints and preview images. | — |
| `render_reference` | Render an HTML mockup to a reference PNG at the LCD's exact size with headless Edge/Chrome (device scale 1). 'query' is passed to the page as ?query, so a prototype that selects its screen from the URL (?page=mainMenu&focus=1) needs no per-page HTML copies. 'queries' renders one PNG per selector into out_dir instead. | `html`, `width`, `height` |

## 声明式布局（XML）

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `layout_reference` | The markup vocabulary for get_layout_xml / apply_layout_xml: widget element names, node attributes and style properties, plus a complete example. Read this once, then write a whole screen in one document. | — |
| `get_layout_xml` | Read the design as layout markup (the same dialect apply_layout_xml accepts), so a page can be edited as one document instead of dozens of property calls. Pass out_file to write the markup to disk and get only a summary + preview back (a 100-page design is >1 MB; keep it out of the model context). | `path` |
| `lint_layout_xml` | Check layout markup without touching the project: unknown elements/attributes/style properties (with 'did you mean'), geometry outside the screen, duplicate ids, unsupported fonts. Pass the markup inline (xml) or as a file written by get_layout_xml. Run this before apply_layout_xml. | — |
| `apply_layout_xml` | Write a whole layout document into the design file. mode=patch (default) updates widgets that exist by id, creates missing ones and leaves everything else untouched; mode=replace rebuilds each screen's widget tree from the document. Validates first, then optionally re-exports IR + C. Pass the markup inline (xml) or as a file (file), e.g. one written by get_layout_xml and edited on disk. | `path` |
| `create_project_from_layout` | Create a new .eez-project from a single layout document: display size, theme and every screen in one call. Fails if the file exists. Optionally exports IR + C immediately. | `path` |

## IO 驱动

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `emit_io_event` | Fire a device event (e.g. press / cw / ccw / toggle) and send the resulting CMD or SET line to the running SDL simulator. | `path`, `device`, `event` |
| `set_sensor_value` | Sample a sensor / move a slider: SET its bound model field. | `path`, `device`, `value` |
| `run_io_scenario` | Replay a sequence of device events. steps is a JSON array of {device, event?, value?, waitMs?}. | `path`, `steps` |
| `observe_state` | Read the latest STATE line from the simulator as key/value pairs. | — |
| `io_dispatch` | Activate one IO control: build its CMD/SET pipe line and send it to the running SDL simulator. | `path`, `input` |

## 其他

| 工具 | 作用 | 必填参数 |
|---|---|---|
| `set_demo_mode` | Turn the example's bench simulation on or off. When off, the generated code drops the drifting speed / wall clock / software dimmer and runs only on externally supplied values (the board or the IO console drives it). The change is written into the IO contract and applied on the next export/generate. | `path`, `simulation` |
| `capture_editor_canvas` | Render pages with EEZ Studio's own LVGL canvas into projects/<name>/shots/canvas/<page>.png (1:1 editor pixels) by launching the portable Studio headlessly. This is the 'editor' side of the pixel diff: follow it with compare_screens { source: 'canvas' } to measure the editor-vs-SDL gap. 'pages' limits the export (default: every page). A page currently open in the editor reuses its live canvas. | — |
