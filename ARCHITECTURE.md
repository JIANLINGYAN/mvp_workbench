# AIDOGUI MVP Workbench · 架构规范

> 本文件是**规范性文档**，优先于任何 UI、任何设计器的默认行为。
> 运行与打包看 [README.md](README.md)，AI 接入看 [MCP-GUIDE.md](MCP-GUIDE.md)。
> 规则与具体工程无关；仓库本身不附带示例工程。

## 1. 定位与红线

EEZ Studio 只做 **UI 设计输入源**。工作台把设计转成**中立的 IR v1**，再由 IR
生成全部 C 代码、LVGL 页面树、仿真器与 IO 面板。

1. **`projects/<名>/project.json` 是唯一真源**；`mvp/` 与 `ui/` 下的 C 全部由 IR 生成，
   不许手写 C 硬做界面。
2. **用户代码唯一落点**是 `projects/<名>/user/`，生成器永不覆盖。
3. **EEZ Flow 用于事件流编排**，但生成物是我们的 MVP 纯 C 骨架，**不是 EEZ 导出格式**，
   也不链接 EEZ 的 C++ flow 运行时。
4. **所见即所得**：样式、字体、图片必须还原，不能为了套骨架而降级。
5. **严格单向依赖**：`port → view → nav → presenter → model → domain`，
   由 `core.arch_check` 静态检查。

数据流是**单向**的：

```
<名>.eez-project (EEZ 设计)  ──eezToIr / export_mvp──▶  project.json (IR，唯一真源)
        ▲                                                   │
        │  没有反向通道（IR 不能反灌设计器）                  ├─▶ mvp/domain|model|presenter|view/*.c
        │                                                   ├─▶ ui/            LVGL 页面树
        └──── 只能靠 MCP create_project 从零重建设计           ├─▶ io.json / IO 面板
                                                            └─▶ sim_sdl.exe / MCP 46 工具
```

因此 `project.json` **不是**设计文件：EEZ Studio 的 Open 只接受 `.eez-project`
单文件。设计文件与工程放在同一个目录：`projects/<名>/<名>.eez-project`，
`START-EEZ-MVP.bat <该文件>` 可以直接打开它。

### 两条创建路径的同一性

| 层 | 唯一实现 |
|---|---|
| 工程/页面/控件默认值 | `eez-studio/packages/mvp-bridge/eez-defaults.ts` |
| 导出（设计 → IR → C） | `eez-studio/packages/mvp-bridge/studio-export.ts::exportMvpFromStudio()` |

Studio 工具栏 **Export MVP C** 与 MCP `export_mvp` 调用同一个导出函数；导出前
`normalizeDesignProject()` 会把设计文件补成与 Studio 新建对象相同的形状
（默认几何、`widgetFlags`、`*Type` 字段、按钮 caption label、LVGL 版本）。
新工程的默认 LVGL 版本为 **9.3.0**（`DEFAULT_LVGL_VERSION`）。

## 2. 生成物的物理分层

`core/layout.py` 是这套映射的**唯一真源**：生成器、IO 生成器、架构检查、
`mvp/ARCHITECTURE.txt` 与 `core.cli layout` 全部读它。每次生成会删除
「受管但本轮未产出」的 `.c/.h` 并记入 `removed`（例如删掉菜单后
`model/menu_behaviour.c` 会被清理）；`user/` 与 `ui/` 在 `mvp/` 之外，永不被扫描。

```
projects/<名>/
  project.json / io.json / <名>.eez-project
  ui/                LVGL C 页面树（ui.c, ui.h, aidogui_objects.h, screens/, images/, fonts/, custom/）
  mvp/
    domain/          L1 纯类型     app_cmd.h / app_cmd.c
    model/           L2 状态       app_model.h/.c, app_model_hooks.h, app_model_fields.h,
                                  menu_behaviour.c, app_io_table.*, io_store.*
    presenter/       L3 纯逻辑     app_edges.c
    view/            L4 LVGL 边界  app_view_hooks.h, app_nav_table.c, view_bind.c,
                                  view_apply.c, view_display.*, view_overrides.*,
                                  assets.h, io_view.*
    ARCHITECTURE.txt / mvp_meta.json / transitions.csv   （数据，不是代码）
  user/              用户自己的代码：app_model_hooks.c / app_view_hooks.c
```

运行时（工程无关）在 `engine/app/runtime/`：`app_types.*`、
`app_types_internal.h`、`app_presenter.*`、`app_nav.*`、`app_view.*`、
`app_bridge.c`、`app_view_api.h`、`view_bind.h`、`view_apply.h`。

**硬规则**：`mvp/domain/`、`mvp/model/`、`mvp/presenter/` 中任何 `.c/.h`
出现 `lvgl.h` / `ui.h` / `aidogui_objects.h` / `lv_obj_t` 等即为架构违规。
`python -m core.cli check <名>` 按目录扫描，pure-C 层可脱离 LVGL 编译。

## 3. 渲染链

| 输入 | 渲染器 | 产物 |
|---|---|---|
| IR | `core/generator.py` + `core/templates/*.tpl` | `mvp/` 分层骨架、`mvp_meta.json`、`transitions.csv` |
| IR | `core/ui_tree_generator.py` | `ui/`（无导入树时自动补） |
| IR 的 IO 契约 | `core/io_generator.py` → `scripts/gen_mvp.py` | `model/app_io_table.*`、`model/io_store.*`、`view/io_view.*` |
| IR | `core/layout.py` | `mvp/ARCHITECTURE.txt`、`core.cli layout` |
| IR + 设计 | `core/vision/` | `shots/sdl/*.png`（精确帧）、`shots/diff/*`（对比报告） |

模板是纯文本 + `${PLACEHOLDER}`，不含 Python 代码。生成器不解析源文件、不读 UI 状态。
生成物只有两类：**可再生成**（每次覆盖）与 **用户代码**（`user/`，只创建一次）。

### 3.1 声明式布局是设计的另一种视图

`eez-studio/packages/mvp-bridge/layout-xml.ts` 把 `.eez-project` 的 LVGL 控件树
读成 / 写成 XML（`<ui><screen><label …/></screen></ui>`），两个方向都走
`eez-defaults.ts` 的同一批构造函数：

```
Layout XML ──apply_layout_xml──▶ .eez-project ──exportMvpFromStudio──▶ project.json ──▶ C
     ▲                                  │
     └──────── get_layout_xml ──────────┘
```

它不新增真源：XML 只是**设计文件的读写格式**，和 Studio 画布、`create_widget`
写的是同一份 JSON。`patch` 模式按 id 增量写、`replace` 模式重建页面控件树。
词表由 `layout_reference` 提供，上百页的文档用 `out_file` / `file` 落盘读写。

### 3.2 像素验证是单向的测量，不参与生成

```
参考图 (HTML→Edge/Chrome，精确视口)        ─┐
编辑画布 PNG (capture_editor_canvas / 无头  ├─▶ core/vision/diff.py ──▶ report.json + diff.png
            Studio，逐页 1:1)               │
SDL 帧 (sim_sdl /SNAP → lv_snapshot)      ─┘
```

编辑器画布走 `packages/main/main.ts` 的 `--mvp-canvas-shots` 入口：正常打开工程，
等 `_fullyLoaded`，由 `packages/project-editor/lvgl/canvas-shots.ts` 逐页渲染
（正在显示的页面直接复用其活画布），写 `shots/canvas/*.png` 后退出；CLI/MCP 只依赖
一行 `MVP_CANVAS_SHOTS_DONE {...}`，所以这条链在终端里可验证。

`/SNAP` 在 `engine/host/main_sdl.c` 里调用 `lv_snapshot_take()`（`LV_USE_SNAPSHOT=1`），
画进 LVGL 自己的缓冲区，由 `engine/host/png_write.c`（stored-deflate，无 zlib）
写盘，所以帧**恰好**是 `SCREEN_WIDTH × SCREEN_HEIGHT`，与窗口/DPI/遮挡无关。
对比层只用标准库（`zlib` 解 PNG），报告给出 changed ratio、差异区域、
**最佳对齐位移**与按控件框的归因；用法与字段见 MCP-GUIDE §5.1。

## 4. IR 里的绑定，别搞混

| 绑定 | IR 字段 | 生成到 | 来源 |
|---|---|---|---|
| 控件 → 命令 | `bindings[]` | `mvp/view/view_bind.c` | EEZ `eventHandlers` 自动推导；MCP `bind_widget_event` 可改 |
| 命令 → 页面 | `flows[]` | `mvp/presenter/app_edges.c` 的 `app_edges[]` | **EEZ Flow 图自动推导**；MCP `add_navigation` 可补 |
| 模型字段 → 控件 | `displayBinds[]` | `mvp/view/view_display.c` | **EEZ 变量表达式自动推导**；MCP 可补 |
| 菜单行为 | screen `menu{}` | `mvp/model/menu_behaviour.c` + `app_model.c` 的 `mvp_menus[]` | 从 IR 生成，工程不手写 |
| 样式 | widget `styles{}` | 页面树里的 `lv_obj_set_style_*` | EEZ 全局样式 + 本地样式合并 |
| 字体 | `fonts[]` | `lv_obj_set_style_text_font` | 内置 `MONTSERRAT_n` → LVGL 内置字体 |
| 主题（暗/亮） | `display.dark_theme` | `ui.c` 的 `lv_theme_default_init(..., dark, ...)` | 设计 `settings.general.darkTheme`；没有它，无背景页面在 SDL 会渲染成浅色，而编辑器是深色 |
| 位图 / 字体资源 | `assets[]` / `fonts[]` | `ui/images/*.c` + `mvp/view/assets.h` | EEZ base64 PNG → LVGL C 数组 |

**两级 Flow 翻译，页面级优先**：页面级 `userPages[].components + connectionLines`
与动作级 `data.actions[]` 都翻译；页面级优先。动作图只告诉「跳到哪」，
「从哪跳」由 `bindings[]` 提供；自环丢弃；只翻译字面量目标（`screenType: "literal"`）；
`useStack` → `NAV_UNLOAD_HIDE`，否则 `NAV_UNLOAD_DEL`；推导出的边 `origin: "eez"`。

**菜单按键命令**由 IR 声明（`up_command` / `down_command` / `push_command` /
`back_command`），缺省 `UP` / `DOWN` / `PUSH` / `BACK`，未声明的命令映射成
`APP_CMD_NONE`。`model_on_cmd` 先调 `mvp_menu_handle()`，它没消费的命令才进
`user/app_model_hooks.c`。

## 5. 设计器表达不了的部分

命令的业务语义（`LOGIN` 之后模型怎么变）EEZ 没有对应物，写在
`user/app_model_hooks.c`：

```c
void model_on_cmd_user(app_model_t * m, app_cmd_t cmd, ...) {
    case APP_CMD_LOGIN:
        snprintf(m->greeting_str, sizeof(m->greeting_str),
                 "Hello, user %d", m->selected_user_index);
}
```

`mvp/model/app_model.c` 与 `mvp/view/view_apply.c` 只是转发薄壳，每次按 IR
重新生成；`user/` 里的文件生成器只创建一次、此后永不覆盖。
`ui/custom/custom.c` 是唯一仍使用 `MVP_USER_BEGIN/END` 的文件（属于页面树）。

## 6. 构建与仿真

- `scripts/build.ps1` → `detect_env.ps1`（工具链）/ `sync_project_conf.py`（色深与字体）
  / `apply_lvgl_patches.py`（LVGL 算术补丁）→ CMake → `engine/build/sim_sdl.exe`。
- `engine/ui_import/.active_project` 指定当前工程目录名（新仓库为空，导入/生成第一个
  工程后写入）。CMake 只认 `projects/<名>/{ui,mvp,user}`，按层 `GLOB` 收集生成的 `.c`。
- `lv_conf.h` 的 `LV_COLOR_DEPTH` 与 `LV_FONT_MONTSERRAT_*` 由构建脚本按 IR 自动同步。
- 仿真管道：`CMD <名>` / `SET <字段> <值>` / `STATE?` / `TAP` / `QUIT`，
  需 `AIDOGUI_SIM_PIPE=1`；MCP 与 IO 面板驱动的是同一条管道。
- 命令派发了但停在当前页（`(stay, model only)`）通常是因为**没有调度边**，
  用 `add_navigation` 补边。

## 7. MCP

`EEZ-Studio-MVP/resources/app/build/mvp-bridge/mcp-server.js` 是 **stdio JSON-RPC** server（无 HTTP），
58 个工具 / 7 组：读设计、改设计文件、改 IR、导出与仿真、**验证（状态 + 像素）**、
**声明式布局（XML）**、IO 驱动。
`assert_state` 断言 M 层状态；`render_frames` / `capture_screenshot` 出精确像素；
`compare_images` / `compare_screens` 做逐像素报告；`apply_layout_xml` /
`create_project_from_layout` 接受整页声明。完整调用顺序、能力边界与排错见
[MCP-GUIDE.md](MCP-GUIDE.md)，工具清单见 [MCP-TOOLS.md](MCP-TOOLS.md)。
界面入口：工具栏 `?`、Help → MCP 使用说明、View → Settings → MCP Server。

`kernel.js` 通过 `MVP_WORKBENCH_ROOT`（或其相对布局）定位 `core/cli.py`，
并自动为子进程注入 `MINGW_HOME` / `CMAKE_HOME` / `SDL2_DIR` / `PATHEXT`。

## 8. 已知限制

- **自定义 TTF 字体转换器未实现**：IR 管道已通（`fonts[].kind = "file"` →
  `mvp/view/assets.h` 声明 + `ui/fonts/*.c` 编译），但 `ofs_y` 基准需逐字体验证。
- `userWidgets[]`（自定义组件）完全不进 IR。
- IO 表渲染仍在 `scripts/gen_mvp.py`（由 `core/io_generator.py` 动态调用），
  是内核里唯一一处对 `scripts/` 的反向依赖。
- `Titillium Web 14` 比 Montserrat 14 窄约 18%，做窄屏行文字时优先用
  `MONTSERRAT_12`，`›` 用 ASCII `>` 代替。
