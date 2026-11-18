# AIDOGUI MVP Workbench

把 **EEZ Studio 设计出的 UI** 变成 **可编译、可仿真、可被 AI 驱动**的纯 C MVP 工程。
工作台本身不附带示例工程：`projects/` 是空的，页面由人或 AI 现建。

```
<name>.eez-project (EEZ 设计) ──导出──▶ project.json (中立 IR，唯一真源)
        ▲                                   ├─▶ mvp/{domain,model,presenter,view}/  纯 C 骨架
        │  或：Layout XML ──apply_layout_xml──┤─▶ ui/                                LVGL 页面树
        │                                   └─▶ sim_sdl.exe                        SDL2 仿真
        │                                            ▲        │
        │                          IDE 里的 AI ── MCP (stdio JSON-RPC，58 个工具) ──┘
        │                                            │
        └──────────────  参考图 / 编辑画布 ◀── 像素级 diff ◀── 精确帧 (SNAP)
```

> 架构规范见 [ARCHITECTURE.md](ARCHITECTURE.md)，AI 接入见 [MCP-GUIDE.md](MCP-GUIDE.md)，
> 工具清单见 [MCP-TOOLS.md](MCP-TOOLS.md)。
>
> **示例工程 #1**：[`projects/KnobDash`](projects/KnobDash/README.md) —— 160×120 三页旋钮仪表
> （RIDE / TRIP / SETTINGS），62 个控件全部由 MCP 从零生成，含 IO 契约与虚拟外设，
> 131 次工具调用可重放。
>
> **示例工程 #2**：[projects/TymphanyPA](projects/TymphanyPA/README.md) —— 160×128 PA / 调音台 LCD，
> 对照 HTML 原型复刻全部 **104 个页面**：76 个屏幕 + 28 个 popup 覆盖层，
> 1054 个控件、272 个 Model 字段、73 个命令、224 条导航边。

---

## 1. 环境

| 依赖 | 要求 | 说明 |
|---|---|---|
| Windows | 10 / 11 x64 | 便携版 Electron 与 MinGW 工具链均为 Windows 版 |
| Python | **3.10+**，命令 `python` 在 PATH | `core/` 只用标准库，不需要 pip 安装 |
| Node.js | **18+** | 只用于跑 MCP server；EEZ Studio 自带 Electron |

`engine/vendor/lvgl/`（LVGL **9.3.0**，含已应用的算术补丁）随仓库/压缩包提供。
`toolchain/`（CMake / MinGW-w64 / SDL2）不入 git，但打包脚本默认把它打进 ZIP；
从源码构建时需自行准备（或用构建机上的 `toolchain/`）。
若 `python` 不在 PATH，可设 `MVP_PYTHON=<python.exe 绝对路径>`。

## 2. 入口

| 入口 | 作用 |
|---|---|
| `START-EEZ-MVP.bat` | 启动便携版 EEZ Studio；可把 `.eez-project` 作为第一个参数拖进来直接打开 |
| `python -m core.cli ...` | 生成 / 校验 / 构建 / 仿真（见 §5） |
| IDE 的 MCP 配置 | 让 AI 通过 58 个工具从零设计、声明整页布局、导出 IR、跑仿真并**逐像素自验**（见 §4） |

### 新建工程的三条路径，产物一致

| | AI / MCP 逐项 | AI / MCP 声明式（推荐） | 人 / Studio 界面 |
|---|---|---|---|
| 建工程 | `create_project`（默认 LVGL 9.3.0） | `create_project_from_layout` | New project 向导（默认 LVGL 9.3.0） |
| 建页面 | `create_page` | XML `<screen>` | 画布上新建 Page |
| 建控件 | `create_widget` | XML 控件元素 | 从 Palette 拖控件 |
| 改样式 | `set_widget_style` | XML `style` / 属性 | 右侧属性面板 |
| 导出 | `export_mvp` | `apply_layout_xml`（默认导出） | 工具栏 **Export MVP C** |

三条路径最终都调用同一个 `exportMvpFromStudio()`：先由
`eez-defaults.ts::normalizeDesignProject()` 把设计文件规范成与 Studio 新建对象
相同的骨架（含 LVGL 版本、页面/控件默认尺寸与 flags、按钮的 caption label），
再交给 `eezToIr()`。因此同一份设计无论由谁创建，IR 与生成的 C 都一致。

LVGL 版本默认 **9.3.0**，可选 `8.4.0 / 9.2.2 / 9.3.0 / 9.4.0 / 9.5.0`。

### 关于「打不开工程」

EEZ Studio 的 **File → Open 只接受 `.eez-project` / `.eez-dashboard` 单文件**，
不能打开文件夹，也不能打开 JSON：

- `projects/<名>/<名>.eez-project` 是**设计文件**，用 Ctrl+O 打开它；
- `projects/<名>/project.json` 是**中立 IR（唯一真源）**，是 C 代码 / 仿真 / MCP 的输入，
  **不是设计文件**。

数据流是单向的 `EEZ 设计 → IR`：改完设计后点工具栏 **Export MVP C**（或 MCP 的
`export_mvp`）重新生成 IR → C；没有「把 project.json 反灌回设计器」的通道。

## 3. 目录结构

```
<根目录>/
  START-EEZ-MVP.bat         启动 EEZ Studio
  README.md  ARCHITECTURE.md  MCP-GUIDE.md  MCP-TOOLS.md
  core/                     Python 内核（headless，零第三方依赖）
    ir/                     中立 IR 模型 + schema.json + 控件注册表
    templates/              纯文本 C 模板（*.tpl）
    generator.py            IR → 分层 C 骨架（唯一渲染器）
    ui_tree_generator.py    IR → LVGL 页面树
    io_generator.py         IR → IO 表 / KV store / 绑定
    layout.py               生成物布局唯一映射（文件 ↔ 层目录）
    arch_check.py           严格单向依赖静态检查
    project.py / cli.py     工程管理与统一 JSON CLI
    vision/                 视觉验证（纯标准库）：png.py / diff.py / render.py
  engine/                   C 运行时 + SDL2 宿主 + CMake
    app/runtime/            app_types / app_presenter / app_nav / app_view / app_bridge
    host/ port/sdl/         管道协议（CMD/SET/GOTO/SNAP/STATE?/TAP/QUIT）、SDL2 移植层、
                            png_write.c（精确帧写盘，无 zlib 依赖）
    vendor/lvgl/            LVGL 9.3.0 源码（随包，开启 LV_USE_SNAPSHOT）
    ui_import/.active_project  当前工程目录名（新仓库为空）
    build/                  sim_sdl.exe / sim_script.exe / SDL2.dll（编译产物）
  projects/                 每个工程一个目录，布局见 projects/README.md
    <名>/
      <名>.eez-project      EEZ 设计文件
      project.json          IR 唯一真源
      io.json               兼容视图（由 IR 导出）
      ui/                   LVGL C 页面树（含 images/、fonts/）
      mvp/                  生成骨架，按层分目录
      user/                 用户自己的代码（唯一落点，生成器永不覆盖）
      shots/                像素验证：reference / canvas / sdl / diff
  eez-studio/               改造版 EEZ Studio 源码 + build/mvp-bridge（MCP 预编译）
  EEZ-Studio-MVP/           便携版 Electron 应用（EEZ Studio.exe）
  scripts/                  构建链 + package.ps1（重新打包脚本）
```

## 4. MCP：让 AI 驱动整套流程

**它是 stdio JSON-RPC，不是 HTTP 服务**：没有端口、没有 URL，界面里不用填地址。
在 IDE 的 MCP 配置里用 `command + args` 拉起进程即可：

```json
{
  "mcpServers": {
    "eez-mvp": {
      "command": "node",
      "args": ["<根目录>/EEZ-Studio-MVP/resources/app/build/mvp-bridge/mcp-server.js"]
    }
  }
}
```

**界面内也能看到说明**（不需要翻文档）：

- 工具栏 `?`（`MCP 使用说明`）→ 弹出完整指南；
- 菜单 **Help → MCP 使用说明**；
- 菜单 **View → Settings → MCP Server (stdio)**，含按当前目录自动填好的配置片段。

共 **58 个工具 / 7 组**：读设计 13、改设计文件 14、改 IR 架构 7、导出与仿真 6、
验证（状态 + 像素）7、声明式布局 5、IO 驱动 5。

两条互补的构建通道：

- **声明式（AI 更擅长）**：`layout_reference` 读词表 → `get_layout_xml` 读出整页（大工程
  用 `out_file` 落盘）→ 改文件 → `lint_layout_xml` 体检 → `apply_layout_xml { file }`
  落盘（默认顺带导出 IR+C）。`create_project_from_layout` 可以一个文档建出整个工程。
- **逐项（微调）**：`create_project / create_page / create_widget / set_widget_style /
  set_widget_props / import_font`，以及架构层的 `add_mvp_command / add_navigation /
  bind_widget_event / set_screen_menu`。

验证从“能跑”升级到“像不像”：`sim_start / sim_send` 驱动行为，
`assert_state` 断言 M 层状态，`render_frames / capture_screenshot` 出**精确像素帧**
（LVGL 软件快照，不是窗口截图），`compare_images / compare_screens` 与参考图逐像素
对比并给出 `content shifted (+2,-1) px` 这类可执行结论；`capture_editor_canvas`
无头拉起便携版 Studio 导出编辑器的 1:1 画布 PNG，`compare_screens
{ source: "canvas", baseline: "sdl" }` 直接量“编辑界面 vs SDL 界面”的差距。
用法与报告字段见 [MCP-GUIDE.md](MCP-GUIDE.md) §5.1。

## 5. 常用命令

在包根目录打开命令行：

```powershell
python -m core.cli list                  # 列出工程 + active
python -m core.cli ir       <name>       # 打印 IR
python -m core.cli validate <name>       # Schema 校验
python -m core.cli generate <name>       # IR → C 骨架（自动补 UI 树）
python -m core.cli check    <name>       # 依赖方向检查
python -m core.cli layout   <name>       # 打印生成物架构图
python -m core.cli build    <name>       # CMake → engine/build/sim_sdl.exe
python -m core.cli export   <name>       # 导出自包含 LVGL 组件树
python -m core.cli export   <name> --portable   # 板端可移植产物（无 LVGL/SDL，附 mvp_app.h + INTEGRATION.md）
python -m core.cli frames   <name>              # 所有页面 → shots/sdl/<page>.png（精确像素）
python -m core.cli editor-canvas <name> --pages startup   # 无头 Studio → shots/canvas（编辑器像素）
python -m core.cli pixel-compare <name>         # shots/reference vs shots/sdl 逐像素报告
python -m core.cli pixel-reference --html ref.html --out ref.png --width 160 --height 120
python -m core.cli pixel-reference --html ref.html --queries "page=a,page=b" --out dir --width 160 --height 128
python -m core.cli font-import <name> --ttf assets/MyFont.ttf --family MYFONT --sizes 10,12,14
python tools/vision-selftest.py                 # 视觉模块自检（加 --editor <名> 连画布导出一起验）
powershell -File scripts/package.ps1     # 重新打一个可分发的完整 ZIP
```

仿真管道（需 `AIDOGUI_SIM_PIPE=1`，MCP 会自动设置）：
`CMD <命令名>` / `SET <字段> <值>` / `GOTO <页面>` / `SNAP <png>` / `STATE?` / `TAP` / `QUIT`。
`GOTO` 直接按名切页（不用走导航图），`SNAP` 让 LVGL 把当前屏幕软件渲染成
`SCREEN_WIDTH × SCREEN_HEIGHT` 的 PNG——这是像素对比唯一可信的来源。
菜单的通用行为（UP / DOWN / PUSH / BACK）由生成器产出
`mvp/model/menu_behaviour.c`；按键命令可在 IR 的 `screen.menu.*_command` 里改；
工程特有逻辑只写在 `user/`。

## 6. 设计还原与已知限制

- **样式 / 字体所见即所得**：EEZ 的全局 + 本地样式合并进 IR，页面树里生成
  `lv_obj_set_style_*`；内置字体 `MONTSERRAT_n` 直接映射到 LVGL 内置字体，
  构建脚本按 IR 自动改 `lv_conf.h` 打开对应字号。
- **图片 → C 数组**：复用 EEZ 自带 `lv_img_conv_v9`，IR 只存 `assets[]` 引用。
- **EEZ Flow 用于事件流编排**（页面级 `userPages[].components + connectionLines`
  优先，动作级 `data.actions[]` 补充），但生成物是我们自己的 MVP 纯 C 骨架，
  不含 EEZ 的 C++ flow 运行时。
- **自定义 TTF 字体转换器未实现**：IR 管道已通（`fonts[].kind = "file"`），
  但 `ofs_y` 基准需逐字体验证；请先用 EEZ 内置字体。
- `userWidgets[]`（自定义组件）目前不进 IR。
- **主题**：设计里的 `settings.general.darkTheme` 经 IR 的 `display.dark_theme` 进入
  `ui.c` 的默认主题；没有它，无背景页面在 SDL 会渲染成浅色，而编辑器画布是深色。
- **编辑器画布的页面根背景**目前不吃设计里的 `bg_color`（用 LVGL 主题底色），
  SDL 侧是按设计画；`compare_screens { source: "canvas", baseline: "sdl" }` 会把它
  归到 `notes[].dominant background differs`，控件级差异看 `boxes[]`。

## 7. 架构红线

1. `projects/<名>/project.json` 是**唯一真源**；`mvp/` 与 `ui/` 全部由 IR 生成，
   不要手写 C 硬做界面。
2. 用户代码唯一落点是 `projects/<名>/user/`，生成器永不覆盖。
3. 严格单向依赖 `port → view → nav → presenter → model → domain`；
   只有 `view/`、nav 与 port 可碰 LVGL，`core.cli check` 静态强制。
4. EEZ Studio 只做设计输入；IR 与生成物是中立格式，不是 EEZ 导出格式。
