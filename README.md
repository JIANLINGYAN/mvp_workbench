# AIDOGUI MVP Workbench

[简体中文](#简体中文) | [English](#english)

把 **EEZ Studio 设计的 UI** 变成 **可编译、可仿真、可被 AI 驱动** 的纯 C MVP 工程。
EEZ Studio 只做「UI 设计输入源」；**唯一真源是中立的 IR**，C 代码、LVGL 页面树、
仿真器、IO 面板、MCP 工具链全部由 IR 生成。

```
EEZ 工程 (.eez-project) ─┐
                         ├─→ 中立 IR v1 (projects/<名>/project.json) ─→ MVP C 骨架 + LVGL C 页面树
IO 契约 (<名>.io.json) ──┘                                          │
                                                                    ↓
                                          core.cli build ─→ sim_sdl.exe（CMD/SET/STATE?/TAP/QUIT 管道）
                                                                    ↑
                                        Studio IO 面板 / 独立 IO 窗口 / MCP（AI 驱动同一条管道）
```

> **规范性文档见 [ARCHITECTURE.md](ARCHITECTURE.md)。** 本文件只讲怎么跑起来。

## 简体中文

### 这是什么

- **EEZ Studio 只是设计器**，改完页面 → 一键「导出 MVP 纯 C 骨架」→ 得到 `project.json`。
- **`project.json` 是唯一真源**。C 代码是可再生成产物；工程自己的代码放在 `projects/<名>/user/`，生成器永不覆盖。
- **SDL2 本地仿真**，`sim_sdl.exe` 通过一条极简文本管道对外暴露：`CMD` / `SET` / `STATE?` / `TAP` / `QUIT`。
- **MCP server** 把这条管道暴露给 IDE 里的 AI（46 个工具），AI 可以读设计、**从零建页面/控件/位图**、改 IR、跑仿真、驱动虚拟外设，并用 `assert_state` / `capture_screenshot` 自己验证结果。

### 快速开始

1. 双击 `START-EEZ-MVP.bat`（打开改造版 EEZ Studio）。
2. 打开 `native-interface-lvgl-with-flow.eez-project`（示例工程，含 `.io.json` 虚拟外设契约）。
3. 点工具栏 **`</> 导出 MVP 纯 C 骨架`** → 写出 `projects/<名>/project.json` 并生成 C 骨架。
4. 按 **F7**（或工具栏「SDL 仿真」）→ 导出 → 构建 → 启动 SDL 窗口 → 自动弹出独立「虚拟 IO 控制台」。
5. 在 SDL 窗口点 **LOGIN** → 跳到 Home 页；在 IO 控制台点「登录按键」→ 同样的 `CMD LOGIN`。

### 目录结构

```
core/                 Python 内核（headless，零 GUI 依赖）
  ir/                 中立 IR 模型 + schema.json + 控件注册表
  adapters/           转化层：外部工具产物 → IR
  templates/          纯文本骨架模板（*.tpl，不含 Python 代码）
  generator.py        IR → C 骨架（唯一渲染器）
  layout.py           生成物布局唯一映射（文件 ↔ 层目录），驱动 ARCHITECTURE.txt / cli layout
  ui_tree_generator.py IR → LVGL C 页面树（工程没有导入树时自动补）
  io_generator.py     IR → IO 表 / KV store / widget 绑定
  project.py          工程管理、IR 读写、io.json 同步
  arch_check.py       严格单向依赖静态检查（按层目录扫描）
  cli.py              统一入口（所有命令返回一段 JSON）
  tests/              24 项回归测试
eez-studio/           改造版 EEZ Studio（独立 git 仓库，GPL-3.0）
  packages/mvp-bridge/ 我们的桥接层：EEZ↔IR、IO 契约、SDL 会话、MCP server
  packages/main/io-window.ts  独立虚拟 IO 控制台窗口
  packages/project-editor/flow/debugger/  IO 面板 / IR 页面预览 / MVP 架构面板
  build/mvp-bridge/mcp-server.js  MCP server（构建产物，被 gitignore）
engine/               C 运行时 + SDL2 宿主 + CMake
  app/runtime/        domain / model / presenter / nav / view（纯 C 或 LVGL 边界清晰）
  host/               SDL 宿主：管道协议 + 性能统计
  port/sdl/           SDL2 移植层
  vendor/lvgl/        LVGL 源码（gitignore，用 scripts/fetch_lvgl.ps1 拉取）
projects/<名>/        自有工程（入库）
  project.json        IR 唯一真源
  io.json             兼容视图（由 IR 导出）
  ui/                 LVGL C 页面树（导入的或生成的）
  mvp/                生成物骨架，按层分目录（S2）
    domain/            L1 纯类型：app_cmd.h/.c
    model/             L2 状态：app_model.*、menu_behaviour.c、IO 表、app_model_user.h
    presenter/         L3 纯逻辑：app_edges.c
    view/              L4 唯一可碰 LVGL：view_bind/display/apply、ui_overrides、images.h、fonts.h、io_view.*
    ARCHITECTURE.txt / mvp_meta.json / transitions.csv   （数据，不是代码）
  user/               用户自己的代码（唯一落点，生成器永不触碰）
app/                  旧 Tauri 工作台（已弃用，勿用）
scripts/              构建链：build.ps1|sh、detect_env、gen_mvp（IO 表）、LVGL 补丁
toolchain/            内置 MinGW / CMake / SDL2（不入库）
```

> **与改造规格 §1.1 的偏差（S2 有意保留）**：UI 页面树仍在工程根的 `ui/`，没有搬进
> `mvp/ui/`。`ui_tree_generator` / 导入适配器 / `packager` / EEZ 导出 / CMake 都以
> `projects/<名>/ui/` 为根，搬动会连带改一大片且不影响分层依赖；S2 只把**生成的 MVP
> 骨架 C** 分到 `mvp/domain|model|presenter|view/`。`core/layout.py` 是这套映射的唯一真源，
> `python -m core.cli layout <名>` 或直接看 `mvp/ARCHITECTURE.txt` 可查每个文件属于哪层。

### 常用命令

```powershell
# EEZ Studio 前端（改 TS 后；不要用 npm run build，clean-build 会删掉构建产物）
cd eez-studio
npm run build-src            # tsc + gulp release，产出 build/mvp-bridge/mcp-server.js
npx tsc                      # 快速增量类型检查

# 内核（都在工作台根目录执行）
python -m core.cli list                     # 列出工程 + 当前 active
python -m core.cli ir        <名>            # 打印 IR
python -m core.cli validate  <名>            # Schema 校验
python -m core.cli generate  <名>            # IR → C 骨架（自动补 UI 树）
python -m core.cli check     <名>            # 依赖方向检查
python -m core.cli build     <名>            # CMake → engine/build/sim_sdl.exe
python -m core.cli build     <名> --if-stale # 源码没变就跳过编译（省 ~20 秒）
python -m core.cli layout    <名>            # 打印生成物架构图
python -m core.cli export    <名>            # 导出自包含 LVGL 组件包

# 回归
python -X utf8 -m unittest discover -s core/tests     # 24 项
node scripts/arch_baseline.mjs verify <名>            # 分层/改名前后仿真行为基线

# 冒烟（eez-studio 目录下）
node tools/mcp-smoke.mjs      # MCP 基础 + 导出生成
node tools/mcp-ai-smoke.mjs   # AI 工具面
node tools/sdl-smoke.mjs      # SDL 管道
node tools/nav-smoke.mjs      # 事件流→跳页闭环（会先杀残留 sim_sdl）
node tools/flow-smoke.mjs     # EEZ Flow 图 → IR 导航边（回归保护）
node tools/nadir9-mcp.mjs tools/fixtures/mcp-e2e.steps.json  # MCP 从零建两页菜单（10 断言）
```

### MCP 配置（编码 IDE）

```json
{
  "mcpServers": {
    "eez-mvp": {
      "command": "node",
      "args": ["d:/work/AI_LVGL_TEST/AIDOGUI_MVP_Workbench/eez-studio/build/mvp-bridge/mcp-server.js"]
    }
  }
}
```

> `build/mvp-bridge/mcp-server.js` 是 **构建产物**（`/build` 在 .gitignore 里）。
> 换机器或清了缓存后必须先在 `eez-studio/` 跑一次 `npm run build-src`。

### IR 里三类东西，别搞混

| 类别 | IR 字段 | 生成的 C | 谁来写 |
|---|---|---|---|
| **控件 → 命令**（点了会发生什么） | `bindings[]` | `mvp/view/view_bind.c` | 从 EEZ 的 `eventHandlers` 自动推导；MCP `bind_widget_event` 可改 |
| **命令 → 页面**（跳到哪一页） | `flows[]` | `mvp/presenter/app_edges.c` | **从 EEZ Flow 图自动推导**（动作图里的 `changeScreen` → 一条 IR 边）；MCP `add_navigation` 可再补 |
| **模型字段 → 控件**（数据显示在哪） | `displayBinds[]` | `mvp/view/view_display.c` | **从 EEZ 表达式自动推导**（属性绑定到变量）；MCP 可再补 |
| **位图资源**（图片） | `assets[]` | `ui/images/*.c` + `mvp/view/images.h` | **从 EEZ 的 base64 PNG 自动转换**（复用 EEZ 自带的 LVGL 转换器） |
| **样式**（颜色/对齐/圆角…） | widget `styles[]` | 页面树里的 `lv_obj_set_style_*` | **从 EEZ 的全局样式 + 本地样式自动合并** |
| **字体** | `fonts[]` | `lv_obj_set_style_text_font` | **EEZ 内置字体 → LVGL 内置 Montserrat**（零转换） |
| **菜单行为**（列表怎么走、怎么调） | screen `menu{}` | `mvp/model/menu_behaviour.c` + `mvp/model/app_model.c` 的 `mvp_menus[]` | **从 IR 生成**：UP/DOWN/PUSH/BACK 由生成器统一处理，工程不再手写这套 C |

菜单的**通用行为**由生成器产出（`mvp/model/menu_behaviour.c`），按键命令可在 IR 的 `menu.up_command` /
`down_command` / `push_command` / `back_command` 里改（缺省 `UP`/`DOWN`/`PUSH`/`BACK`；未声明的命令
映射成 `APP_CMD_NONE`，不会误触）。`model_on_cmd` 先调 `mvp_menu_handle()`，它没消费的命令才交给
`user/app_model_hooks.c`，所以设备特有逻辑（弹窗、恢复出厂…）仍留在用户目录里。

### EEZ 的设计怎么变成我们的代码

EEZ Studio 是**设计时的事实来源**（页面、控件、事件、Flow 动作图、变量表达式），
但**导出的 C 必须是我们的 MVP 形态**——不是 EEZ 的 flow 引擎（`eez-flow.cpp` / C++ 运行时）。
转换全部发生在 `packages/mvp-bridge/ir.ts`：

```
EEZ 设计                                我们的 IR                    生成的 C
────────────────────────────────────────────────────────────────────────────────────────
widget.eventHandlers                    bindings[]                  mvp/view/view_bind.c
  {handlerType:"flow", action:"login"}
        │
        ▼
页面级 Flow 图 + 动作级 Flow 图           flows[]                     mvp/presenter/app_edges.c
  页面: userPages[].components            {from:"Main", on:"LOGIN",
    + connectionLines                       to:"Home", policy:"HIDE",
  动作: data.actions[]                      origin:"eez"}
    ├─ LVGLActionComponent{changeScreen:X}  {from:"Home", on:"LOGIN",
    └─ CallActionActionComponent{action}     to:"Main", policy:"HIDE"}
        │                                     origin:"eez"}
        ▼
EEZ 变量表达式                          displayBinds[]              mvp/view/view_display.c
  label.text = "greeting_str"            {screen:"Home", widget:
  label.textType = "expression"           "greeting_str", field:
                                          "greeting_str", prop:"text"}
        │
        ▼
EEZ 位图 (base64 PNG)                    assets[]                   ui/images/*.c
  data.bitmaps[]                          {name:"logo_lvgl",          + mvp/view/images.h
                                           symbol:"ui_img_logo_lvgl"}
        │
        ▼
EEZ 样式 (全局 + 本地)                   widget styles[]            页面树里的 setter
  localStyles.definition                  {"DEFAULT": {              lv_obj_set_style_bg_color(…)
   {screen:{state:{props}}}                "text_font":"MONTSERRAT_20"  lv_obj_set_style_text_font(…)
                                            "text_align":"CENTER"}}
        │
        ▼
EEZ 字体                                  fonts[]                   lv_obj_set_style_text_font
  "MONTSERRAT_20"                          {name:"MONTSERRAT_20",     (&lv_font_montserrat_20)
                                            kind:"builtin"}
        │
        ▼
EEZ 自己的运行时                         presenter + 纯 C 边表         mvp_presenter.c
  (C++ / eez-flow.cpp)                   （无 C++，无 EEZ 运行时）      mvp_edges[]
```

要点：

- EEZ 用**两张 Flow 图**表达导航：**页面级**（页画布上的 `components` + `connectionLines`）
  和**动作级**（`data.actions[]`）。两张都翻译，**页面级优先**。
- 示例工程就是两张都用：Main 页的 Login 走动作级（`CallAction` → action "login" → Home），
  Home 页的 Logout 走页面级（`LVGLActionComponent{changeScreen: Main}`）。
  如果只按动作级推导，Logout 会得到一个 Home→Home 的自环而被丢掉——**Logout 就废了**。
- **动作图只告诉我们「跳到哪」；「从哪跳」由绑定提供** —— 同一个 action 被多个页面
  复用时，每处绑定生成一条边。
- **自环会被丢弃**（目标页 == 当前页），因为那是一次空导航。
- 只翻译**字面量**目标（`screenType: "literal"`）；动态目标留在设计侧，用 MCP 补边。
- EEZ 的 `useStack`（保留上一页）映射成 `NAV_UNLOAD_HIDE`（保留在下面），
  否则 `NAV_UNLOAD_DEL`（销毁）。
- 翻译出来的边 `origin` 是 `"eez"`，可以在 IR 里区分「从设计来的」和「人手加的」。
- **重新导出不会覆盖人加的东西**：新推导的优先，旧 IR 里多出来的合并保留。
- 设计器表达不了的逻辑（`model_on_cmd_user` / `view_apply_user`）写在 `user/` 的钩子文件里，
  生成器只创建一次、此后永不覆盖；`mvp/model/app_model.c` / `mvp/view/view_apply.c` 只是转发薄壳。
  旧工程的 `MVP_USER_BEGIN/END` 块在首次生成时自动迁移进 `user/`。

### 字体：内置的零成本，自定义的走转换

EEZ 的**内置字体就是 LVGL 内置的 Montserrat**（EEZ 自己的构建也是这么映射的：
`#if LV_FONT_MONTSERRAT_20` → `&lv_font_montserrat_20`）。所以：

- 设计里写 `MONTSERRAT_20` → 生成 `lv_obj_set_style_text_font(o, &lv_font_montserrat_20, 0)`，
  并由构建脚本**自动在 `lv_conf.h` 里打开 `LV_FONT_MONTSERRAT_20`**——
  只带用得到的字号，不浪费 flash。
- **自定义 TTF 字体**（EEZ 里的 `assets/fonts/*.ttf`）需要 TTF → LVGL 字体的转换。
  IR 侧管道已通（`fonts[].kind = "file"`），转换器待补；在此之前请用 EEZ 内置字体，
  或用 LVGL 官方的 `lv_font_conv` 离线生成后放进工程目录。

### 启动 SDL：不会每次都重编译

「启动 SDL / F7」= 导出 → 编译 → 启动。编译是慢的一步，所以：

- **源码没变就跳过编译**：`core.cli build --if-stale` 用「生成源文件内容哈希 + 产物时间戳」
  判断是否需要真编译。实测首次 22 秒，之后 **0.6 秒**。
- **有进度**：编译日志实时推到 IO 面板 / 独立 IO 控制台，带阶段（导出 / 编译 / 启动）
  和耗时；失败会直接显示在控制台里，不再只写进 devtools。

```
IO 面板 / 独立控制台
┌─────────────────────────────────────────────┐
│ [导出] … 0s                                  │
│ ▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  │
│ [编译] … 3s   [ 94%] Built target ui         │
└─────────────────────────────────────────────┘
```

> 仍然会「点了没反应」的唯一常见原因：命令派发了，但没有调度边时 presenter 走
> `(stay, model only)` 分支，停在当前页。见 [ARCHITECTURE.md §4](ARCHITECTURE.md#4-ir-的三类绑定与诊断方法)。

## English

This workbench turns **EEZ Studio** LVGL designs into **compilable, simulable, AI-drivable**
pure-C MVP projects. EEZ Studio is only a *design input source*; the single source of truth
is the neutral IR (`projects/<name>/project.json`), from which the C skeleton, the LVGL page
tree, the SDL simulator, the IO panel and the MCP tool surface are all generated.

```
.eez-project ─┐
              ├─→ neutral IR v1 ─→ MVP C skeleton + LVGL C page tree ─→ sim_sdl.exe
*.io.json  ───┘                                                  (CMD/SET/STATE?/TAP/QUIT pipe)
```

- **EEZ Studio** stays a designer. One toolbar button exports the neutral IR.
- **`project.json` is the single source of truth.** Everything in `mvp/` is regenerated
  into layer directories `mvp/{domain,model,presenter,view}/` (the only LVGL-facing
  layer is `view/`); the project's own code lives in `projects/<name>/user/` and is never
  overwritten. The LVGL page tree stays at `projects/<name>/ui/` (deliberate deviation
  from the refactor spec, to avoid touching the importers, page-tree generator, packager
  and EEZ export). `core/layout.py` is the single source of this map.
- **The SDL simulator** speaks a tiny text protocol on stdin/stdout, which is also what
  the IO panel, the standalone IO console and the MCP tools drive.
- **MCP server** (`build/mvp-bridge/mcp-server.js`, 46 tools) lets an IDE agent author a
  screen from nothing (pages, widgets, styles, bitmaps), edit the IR, build, simulate,
  fire virtual-peripheral events, and assert the result (`assert_state`, `capture_screenshot`).

The IR distinguishes three kinds of wiring — widget→command, command→screen, and
model-field→widget — and only the first is derived automatically from the design file.
See [ARCHITECTURE.md](ARCHITECTURE.md) for the normative specification.
