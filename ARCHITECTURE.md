# 架构规格 v1（Architecture-first）

> 本文件是工程重构的**规范性文档**，优先于任何 UI、任何设计器、任何生成工具。
> 核心原则：**以代码框架为准**。页面只是输入，架构才是产品。

## 0. 目标

1. 减轻开发压力：任意 UI 工具产出 → 一次转化 → 可编译、可仿真、可测试的工程。
2. 减少耦合：严格单向依赖，Model / Presenter 可脱离 LVGL 单独编译与单测。
3. 快速集成：导出**自包含组件包**，不引入任何额外运行时依赖。
4. 可测试：同一份事件契约驱动 PC 仿真、IO 模拟、脚本测试、IDE 里的 AI。

## 1. 分层

```
L0  Source       外部工具产物（EEZ Studio 工程 / AIDOGUI 导出 C 树 / GUI Guider …）
                 只读，永不回写
L1  Adapter      转化层：Source → IR。每种工具一个 adapter，互不感知
L2  IR           中立工程模型（唯一真源，projects/<名>/project.json）
L3  Architecture 架构层：IR + 骨架模板 → C 代码（core/templates）
L4  Runtime      运行层：domain / model / presenter / nav+view / port
L5  Tooling      EEZ Studio 改造版 + Python 内核 CLI（headless）+ MCP server
L6  Export       导出：自包含 LVGL 组件包
```

### 1.1 转化层（L1）

- 唯一职责：`Source → IR`。禁止生成 C、禁止修改源文件、禁止读 IR 之外的项目状态。
- 接口：`core/adapters/base.py::SourceAdapter`，`detect(path) -> bool`、`convert(path) -> IRProject`。
- 目前实现两套：
  - `core/adapters/aidogui.py` —— AIDOGUI 导出 C 树 → IR（正则扫描导出代码风格，不是 AST）。
  - `eez-studio/packages/mvp-bridge/ir.ts` —— EEZ 工程 → IR（TypeScript，跑在 Studio / MCP 进程里）。
    **含 EEZ Flow → IR 导航边的翻译**（见 §4.1）：设计时用 EEZ 的 Flow 画布，
    生成的 C 用我们的 MVP 边表。
- 两条转化路径产出**同一份 IR v1**，L2 以下完全一致。

### 1.2 IR（L2）

- 文件：`projects/<名>/project.json`，`ir_version = 1`，由 `core/ir/schema.json` 校验。
- **唯一真源**：所有 UI 微调、事件流、IO 契约、导航策略都写在这里。
- 每个 widget 同时保存 `props`（当前值）与 `source_props`（导入时的原始快照）。
  微调改 `props`，生成器 diff 两者产出 `mvp/view/ui_overrides.c`，**原始导出树保持只读**。
- 兼容：`io.json` 继续存在，由 IR 单向同步导出，供 C 运行时与 IO 面板消费。
- **新导入 = 新项目**。不做重导入合并，不做 overlay 叠加，不做回写设计器。
  （唯一例外是 Studio 侧 `preserveArchitecture()`：重新导出时把上一次的
  `flows` / `bindings` / `commands` / `fields` 并回来，避免抹掉用户在
  「MVP 架构」面板或 MCP 里加的东西。）

### 1.3 架构层（L3）

- 骨架模板放在 `core/templates/*.tpl`，纯文本 + `${PLACEHOLDER}`，**不含 Python 代码**。
- `core/generator.py` 是唯一渲染器：`IR → C`。不解析源文件、不读 UI 状态。
- **生成物按层物理分目录**（S2），映射的唯一真源是 `core/layout.py`：
  `core.generator` / `core.io_generator` 通过它写入，`core.arch_check` 通过它判定层次，
  `engine/CMakeLists.txt` 按层 `GLOB`，`mvp/ARCHITECTURE.txt` 与 `core.cli layout` 由它生成。
  每次生成会删除 `mvp/` 顶层或层目录里「受管但本轮未产出」的 `.c/.h`（陈旧扁平文件清理），
  `removed` 写进生成结果；`user/` 与 `ui/` 在 `mvp/` 之外，永不被扫描。
- 生成物分两类：
  - **可再生成**（每次覆盖）：`mvp/domain|model|presenter|view/*.c|*.h`，
    以及 `mvp_meta.json`、`transitions.csv`、`ARCHITECTURE.txt`
  - **用户代码**（永不覆盖）：`projects/<名>/user/` 下的手写钩子
- **用户代码的落点**（唯一）：`projects/<名>/user/`
  - `app_model_hooks.c` → `model_on_cmd_user()` —— 命令对模型状态做什么（模型层，纯 C）
  - `app_view_hooks.c`  → `view_apply_user()`  —— 设计表达不了的视图逻辑（视图层，可用 LVGL）
  生成器**只创建一次**，此后永不触碰；生成物里只留一个转发用的薄壳，
  所以骨架可以随时重新生成。
  旧的 `MVP_USER_BEGIN/END` 块在首次生成时会被**迁移**到 `user/`（连同原来的 `#include`）。
- **USER 块机制**：`custom/custom.c` 仍然使用 `MVP_USER_BEGIN/END`（它是导入的 UI 树的一部分，
  不由我们生成）。`mvp/model/app_model.c` / `mvp/view/view_apply.c` 已不再使用 USER 块。
- 严格单向依赖（见 §2）。

### 1.4 运行层（L4）

```
port/  →  view/(view_bind, view_display, view_apply, ui_overrides)  →  nav  →  presenter  →  model  →  domain
                         ↑ 只有这一层允许 include lvgl.h / ui.h / aidogui_objects.h

projects/<名>/mvp/
  domain/     app_cmd.h/.c                         纯 C
  model/      app_model.h/.c, app_model_hooks.h, menu_behaviour.c, IO 表   纯 C
  presenter/  app_edges.c                         纯 C
  view/       app_nav_table.c, view_bind.c, view_display.c, view_apply.c,
              ui_overrides.*, images.h, fonts.h, io_view.*   ← 唯一 LVGL 边界
  ARCHITECTURE.txt / mvp_meta.json / transitions.csv        （数据，不是代码）
```

- `domain`：纯 C。`app_screen_id_t` / `app_cmd_t` / `mvp_edge_t` / `nav_unload_policy_t`。
- `model`：纯 C。状态 + `model_on_cmd()`。工程字段由 `app_model_user.h` 并进 `app_model_t`。
- `presenter`：纯 C。command → model hook → navigator → view refresh。
  通过 `mvp_hooks.h` 的**纯 C 函数指针接口**调用 nav / view，测试时链接 stub。
- `nav` + `view`：允许依赖 LVGL 与导入的 UI 树。
  - `view_bind.c` —— 控件 → 命令（生成）
  - `view_display.c` —— 模型字段 → 控件（生成）
  - `mvp/view/view_apply.c` —— 转发薄壳，真正逻辑在 `user/app_view_hooks.c`（永不覆盖）
  - 两者都由 `mvp_bridge.c::mvp_view_refresh()` 调用。
- `port`：SDL2（PC）/ 用户板级（不在本工程实现）。

**硬规则**：`mvp/domain/` `mvp/model/` `mvp/presenter/` 中任何 `.c/.h` 出现 `lvgl.h`、
`ui.h`、`aidogui_objects.h`、`lv_obj_t` 等即为架构违规，由 `core/arch_check.py`
**按目录扫描**静态检查（旧扁平工程回退到文件名判定，直到重新生成）。

### 1.5 工具层（L5）

- **EEZ Studio 改造版**（`eez-studio/`，独立 git 仓库，GPL-3.0，上游基线 `329d8c3`）。
  改造集中在 `packages/mvp-bridge/`（10 个 TS 文件）与三个新面板：
  `IO 面板` / `IR 页面预览` / `MVP 架构`。
- **Python 内核** `python -m core.cli <command>`：所有命令返回**一段 JSON**，
  调用方（Studio renderer / MCP server）用子进程方式拉起，无 HTTP 服务、无 Node 后端。
- **MCP server**：`eez-studio/build/mvp-bridge/mcp-server.js`（stdio，46 个工具）。
  它是 `npm run build-src` 的**产物**（`/build` 被 gitignore），不是入库文件。
- **仿真宿主**：`engine/host/main_sdl.c` + `engine/port/sdl/port_sdl.c`。
  管道协议 `CMD` / `SET` / `STATE?` / `TAP` / `QUIT` 由 `AIDOGUI_SIM_PIPE=1` + stdin 是管道共同开启。

> 关于开源 UI 编辑器的调研结论（保留备查）：`lvgl/lvgl_pro` 编辑器本体闭源；
> `eez-open/studio` 是 GPL-3.0，直接搬运会有许可证传染。
> 本项目采用 EEZ Studio **改造**而非内嵌自研编辑器。

### 1.6 导出（L6）

- `core/packager.py` 产出 `dist/<Project>-ui-bundle/`：
  - `lvgl/`：工程所使用的原始 LVGL 版本完整源码（不改动）
  - `ui/`：导入并适配后的 UI C 树
  - `mvp/`：`domain|model|presenter|view/` 分层生成骨架（bundle 的 CMake 同样按层 GLOB）
  - `runtime/`：domain / model / presenter / nav / view
  - `port/sdl/`：PC 参考移植（可选）
  - `lv_conf.h` / `CMakeLists.txt` / `README.txt`
- **生成代码零额外依赖**：除 LVGL 本身与标准 C 库外不依赖任何库；
  `port/` 由使用者按目标板自行适配。
- 本工程只保证 **PC SDL2 仿真 + 脚本测试通过**，不承诺任何板级可用性。

## 2. 依赖规则（严格单向）

| From \ To | domain | model | presenter | nav | view | port | UI 树 | LVGL |
|---|---|---|---|---|---|---|---|---|
| domain | - | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| model | ✓ | - | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| presenter | ✓ | ✓ | - | 仅经 hooks | 仅经 hooks | ✗ | ✗ | ✗ |
| nav | ✓ | ✓ | ✗ | - | ✓ | ✗ | ✓ | ✓ |
| view | ✓ | ✓ | ✗ | ✓ | - | ✗ | ✓ | ✓ |
| port | ✓ | ✗ | ✓ | ✓ | ✓ | - | ✓ | ✓ |
| UI 树 | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | - | ✓ |

- 禁止任何反向 include；禁止跨层直接访问全局状态。
- Presenter 不持有 `lv_obj_t`、不调用任何 `lv_*` 函数。
- 导航与视图刷新通过 `mvp_hooks_t`（函数指针表）注入，PC 单测用 stub 替换。

## 3. 目录规范

```
core/                         Python 内核（headless，零 GUI 依赖）
  ir/           schema.json / model.py / widgets.json
  adapters/     base.py / aidogui.py
  templates/    *.tpl（纯文本骨架模板）
  generator.py  IR → C 骨架
  layout.py     生成物布局唯一映射（文件 ↔ 层目录）；ARCHITECTURE.txt / cli layout 的来源
  ui_tree_generator.py  IR → LVGL C 页面树
  io_generator.py  IR → IO 表（当前仍委派 scripts/gen_mvp.py，见 §6）
  project.py    工程创建 / 载入 / 保存 / io.json 同步
  packager.py   导出组件包
  arch_check.py 依赖方向静态检查（按层目录扫描）
  cli.py        统一入口
  tests/        Python 回归测试（24 项）
eez-studio/                  EEZ Studio 改造版（独立 git 仓库）
  packages/mvp-bridge/       EEZ↔IR 桥接 + MCP server
  packages/main/io-window.ts 独立 IO 控制台窗口
engine/         C 运行时 + SDL2 宿主 + CMake + vendor/lvgl
projects/<名>/  自有工程文件（入库）
  project.json  IR 唯一真源
  io.json       兼容视图（由 IR 生成）
  ui/           LVGL C 页面树（导入的只读，或生成的）
  mvp/          生成物骨架（按层分目录）
    domain/     L1 纯类型：app_cmd.h/.c
    model/      L2 状态：app_model.h/.c、app_model_hooks.h、menu_behaviour.c、IO 表
    presenter/  L3 纯逻辑：app_edges.c
    view/       L4 唯一 LVGL 边界：app_nav_table.c、view_bind.c、view_display.c、
                view_apply.c、ui_overrides.*、images.h、fonts.h、io_view.*
    ARCHITECTURE.txt / mvp_meta.json / transitions.csv（数据，不是代码）
  user/         用户自己的代码（唯一落点，生成器永不触碰）
scripts/        构建链：build.ps1|sh、detect_env、gen_mvp（IO 表）、LVGL 补丁
toolchain/      内置 MinGW / CMake / SDL2（不入库）
```

> **与 `MVP-ARCHITECTURE-PLAN.md` §1.1 的偏差（S2 有意保留）**：规格把 UI 页面树画在
> `mvp/ui/`，实现仍放在工程根 `ui/`。原因：`ui_tree_generator`、导入适配器、`packager`、
> EEZ 导出、`ui/CMakeLists.txt` 都以 `projects/<名>/ui/` 为根，搬进 `mvp/` 会连带改一大片
> 且与依赖方向无关。S2 只把**生成的 MVP 骨架 C** 分层；`mvp/` 之外的内容一律不动。

## 4. IR 的三类绑定，与诊断方法

| 绑定 | IR 字段 | 生成到 | 来源 |
|---|---|---|---|
| 控件 → 命令 | `bindings[]` | `mvp/view/view_bind.c` → `mvp_bind_btn()` | EEZ `eventHandlers` 自动推导；MCP `bind_widget_event` 可改 |
| 命令 → 页面 | `flows[]` | `mvp/presenter/app_edges.c` → `mvp_edges[]` | **EEZ Flow 图自动推导**；MCP `add_navigation` 可再补 |
| 模型字段 → 控件 | `displayBinds[]` | `mvp/view/view_display.c` → `mvp_view_display_apply()` | **EEZ 变量表达式自动推导**；MCP 可再补 |
| 位图资源 | `assets[]` | `ui/images/*.c` + `mvp/view/images.h` | **EEZ 位图自动转换**（PNG → LVGL C 数组） |
| 样式 | widget `styles{}` | 页面树里的 `lv_obj_set_style_*` | **EEZ 全局样式 + 本地样式自动合并** |
| 字体 | `fonts[]` | `lv_obj_set_style_text_font` | **EEZ 内置字体 → LVGL 内置字体** |
| 菜单行为 | screen `menu{}` | `mvp/model/menu_behaviour.c` + `mvp/model/app_model.c` 的 `mvp_menus[]` | **从 IR 生成**（UP/DOWN/PUSH/BACK 统一处理，工程不再手写） |

菜单按键命令由 IR 声明（`up_command` / `down_command` / `push_command` / `back_command`），
缺省为 `UP` / `DOWN` / `PUSH` / `BACK`；未声明的命令映射成 `APP_CMD_NONE`。生成器只在 IR 有菜单时
产出 `mvp/model/menu_behaviour.c`，菜单删除时会同步删除该文件。`model_on_cmd` 先调 `mvp_menu_handle()`，
未被消费的命令才进入 `user/app_model_hooks.c`。

### 4.1 EEZ 设计 → 我们的代码（已实现）

**设计意图**：EEZ Studio 拥有设计（页面、控件、事件、Flow 动作图、变量表达式），
但**生成出来的 C 必须是我们的 MVP 形态**，不是 EEZ 的 flow 引擎
（`eez-flow.cpp` / C++ 运行时）。转换发生在 `packages/mvp-bridge/ir.ts`。

```
EEZ 设计                                IR v1                        生成的 C
───────────────────────────────────────────────────────────────────────────────────
widget.eventHandlers                    bindings[]                   mvp/view/view_bind.c
  {handlerType:"flow", action:"login"}
        │
        ▼
页面级 Flow 图 + 动作级 Flow 图           flows[]                      mvp/presenter/app_edges.c
  页面: userPages[].components            {from, on, to, policy,
    + connectionLines                      widget, origin:"eez"}
  动作: data.actions[]
    ├─ LVGLActionComponent{changeScreen:X}
    └─ CallActionActionComponent{action}
        │
        ▼
label.text = "greeting_str"             displayBinds[]               mvp/view/view_display.c
label.textType = "expression"             {screen, widget, field, prop}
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
EEZ 自己的运行时                          presenter + 纯 C 边表          mvp_presenter.c
                                           （无 C++，无 EEZ 运行时）      mvp_edges[]
```

#### 导航边（`flows[]`）的翻译规则

EEZ 用**两张 Flow 图**表达导航，设计里可以只用其中一张，也可以两张都用：

| 图 | 位置 | 例子（示例工程） |
|---|---|---|
| **页面级 Flow** | `userPages[].components[]` + `connectionLines[]` | Home 页画布上：`Logout --PRESSED--> LVGLActionComponent{changeScreen: Main}` |
| **动作级 Flow** | `data.actions[]`（每个动作一张图） | `Login --PRESSED--> CallActionActionComponent{action:"login"}` → 动作图里 `changeScreen: Home` |

翻译算法（`packages/mvp-bridge/navigation.ts`）：

1. 对每个控件（widget），从它的 `objID` 出发在**页面级图**里做广度优先遍历（最多 6 跳）：
   - 遇到 `LVGLActionComponent` → 取它的 `changeScreen` 效果 → 目标页；
   - 遇到 `CallActionActionComponent` → 取它的 `action` 名 → 找到该动作图 → 再取 `changeScreen` → 目标页。
2. **页面级图没找到**时，回退到控件 `eventHandlers` 里 `action` 指向的动作图。
3. 得到目标页后，结合**绑定**（控件→命令）生成一条边：`<来源页> --<COMMAND>--> <目标页>`。
4. **自环丢弃**（目标页 == 来源页）。
5. 只翻译**字面量**目标（`screenType: "literal"`）；动态目标留在设计侧，用 MCP 补边。
6. `useStack: true`（EEZ 保留上一页）→ `NAV_UNLOAD_HIDE`；否则 `NAV_UNLOAD_DEL`。

**页面级优先**很重要：示例工程里 `Home.Logout` 的 `eventHandlers` 也写着 `action:"login"`
（那是 EEZ 生成的公共动作），但 Home 页画布上真正画的是 `changeScreen: Main`。
按页面级优先，`Logout` 才会正确回到 Main；只按动作级推导会得到一个自环（Home→Home）而被丢掉。

翻译出来的边 `origin = "eez"`，与手工写的 `"user"` 区分开。

#### 显示绑定（`displayBinds[]`）的翻译规则

EEZ 把控件属性绑定到流变量靠「属性 + 属性类型」两个字段：

| EEZ | 含义 | IR |
|---|---|---|
| `text` + `textType: "expression"` | label 显示变量 | `{prop: "text"}` |
| `selected` + `selectedType: "expression"` | dropdown 选中项索引 | `{prop: "selected"}` |
| `options` + `optionsType: "expression"` | dropdown 选项 | `{prop: "options"}` |

表达式文本就是变量名。只有**标量**变量能映射（数组/结构体没有 IR 字段类型，跳过）。
生成器按 `prop` + 控件类型选择 LVGL setter，写进 `view_display.c`。

**重新导出不覆盖人加的东西**（`studio-export.ts::preserveArchitecture`）：
新推导的优先，旧 IR 里多出来的合并保留（同 `from`+`on` / 同 `screen.widget.prop` 去重）。

回归保护：`eez-studio/tools/flow-smoke.mjs`。

#### 图片资源（`assets[]`）

EEZ 把位图以 **base64 PNG** 存在工程文件里（`data.bitmaps[]`），控件用名字引用
（`LVGLImageWidget.image = "logo_lvgl"`）。

转换在**适配层**（`packages/mvp-bridge/assets.ts`）完成：

1. 复用 EEZ 自带的 LVGL 图片转换器（`lv_img_conv_v9`，LVGL 官方 `lv_img_conv` 的 JS 移植），
   把 PNG 转成 LVGL 的 `lv_image_dsc_t` C 数组；
2. 产物写到 `projects/<名>/ui/images/ui_img_<名字>.c`（与导入的 UI 树同级的**资源区**）；
3. IR 里只记录**引用**：`assets[] = {name, kind:"image", symbol, file}`——像素留在设计文件里，
   `project.json` 不会膨胀；
4. 生成器产出 `mvp/view/images.h`（`extern const lv_image_dsc_t <symbol>;`），
   `ui_tree_generator` 在页面树里写 `lv_image_set_src(o-><widget>, &<symbol>)`，
   并把资源 `.c` 加进生成的 `ui/CMakeLists.txt`。

**重新导出**会重新转换位图（覆盖 `ui/images/*.c`），这是有意的：像素是设计侧的事实来源。

> 颜色格式跟随工程的 `LV_COLOR_DEPTH`（本工程 32 → ARGB8888）。
> 若目标板是 16 位，需要在适配层按目标色深重新转换。

### 4.3 样式与字体（所见即所得）

#### 样式

EEZ 的样式分两层，都是 `{ "<屏幕>": { "<状态>": { <属性> } } }` 的形状：

- **全局样式**：`data.lvglStyles.styles[]`（具名、可复用）
- **本地样式**：`widget.localStyles.definition`（覆盖全局）

适配层把两者合并成**该控件在该屏幕上的有效样式**，写进 IR 的 widget `styles{}`。
IR 保留 **LVGL 自己的属性名和取值写法**（`"CENTER"`、`"LV_OPA_TRANSP"`、`"0xffffff"`），
所以内核不需要第二套词汇；属性 → setter 的映射集中在 `core/styles.py`：

```
EEZ 属性名                     LVGL setter
bg_color                   →  lv_obj_set_style_bg_color(obj, lv_color_hex(0x...), sel)
text_font                  →  lv_obj_set_style_text_font(obj, &lv_font_montserrat_20, sel)
text_align: "CENTER"       →  lv_obj_set_style_text_align(obj, LV_TEXT_ALIGN_CENTER, sel)
radius                     →  lv_obj_set_style_radius(obj, 4, sel)
```

选择器 `sel` = `LV_PART_MAIN`（默认状态）或 `LV_PART_MAIN | LV_STATE_PRESSED` 等，
所以按下的按钮可以有自己的颜色。

**按钮标题的特殊处理**：EEZ 里按钮的标题是一个子 label，我们自己生成它（并居中），
所以标题的**文字类**样式（`text_font`/`text_color`/…）要上提到按钮——LVGL 的文字样式
会被子控件继承；而标题的**布局类**样式（`align` 等）丢弃（我们已经居中了）。

#### 字体

**EEZ 的内置字体就是 LVGL 内置的 Montserrat 字号**——EEZ 自己的构建就是这么映射的
（`eez-studio/packages/project-editor/lvgl/build.ts`：`#if LV_FONT_<NAME>` →
`&lv_font_<name>`）。我们照做，零转换成本：

1. 适配层把 `text_font: "MONTSERRAT_20"` 映射成 `fonts[] = {name, kind:"builtin",
   symbol:"lv_font_montserrat_20", size:20}`；
2. `scripts/sync_project_conf.py` 读工程的 IR，**在 `engine/lv_conf.h` 里打开
   用到的 `LV_FONT_MONTSERRAT_n`**（和已有的 `LV_COLOR_DEPTH` 同步同一套机制）——
   只带用得到的字号，不浪费 flash；
3. 生成器写 `lv_obj_set_style_text_font(obj, &lv_font_montserrat_20, LV_PART_MAIN)`。

**自定义 TTF 字体**（EEZ 的 `assets/fonts/*.ttf`）需要 TTF → LVGL 字体的转换。
IR 侧管道已通（`fonts[].kind == "file"` → `mvp/view/fonts.h` 声明 + `ui/fonts/*.c` 编译），
但**转换器尚未实现**：EEZ 的内置字体已覆盖绝大多数设计；需要自定义字体时，
可用 LVGL 官方的 `lv_font_conv` 离线生成后放进工程目录。
（候选方案：从 EEZ 工程里已渲染的字形位图直接组装 LVGL 的 `lv_font_fmt_txt` 字体，
不需要 TTF，但 `ofs_y` 的基准约定需要逐字体验证。）

### 4.4 设计器表达不了的部分
命令的业务语义（`LOGIN` 之后模型怎么变）EEZ 没有对应物，写在
`user/app_model_hooks.c`（用户代码唯一落点）：

```c
void model_on_cmd_user(app_model_t * m, app_cmd_t cmd, ...) {
    case APP_CMD_LOGIN:
        snprintf(m->greeting_str, sizeof(m->greeting_str),
                 "Hello, user %d", m->selected_user_index);
}
```

`mvp/model/app_model.c` 只是转发薄壳，每次按 IR 重新生成；`user/` 里的文件
生成器只创建一次、此后永不覆盖。旧工程的 `MVP_USER_BEGIN/END` 块首次生成时自动迁移进 `user/`。

### 4.5 「点了没反应」怎么诊断

命令派发了但没有调度边时，presenter 走 `(stay, model only)` 分支：

```
[presenter] MAIN --LOGIN--> (stay, model only)
ACK CMD LOGIN ok
```

界面上毫无变化，但管道层回 `ok`。看到这个日志就说明：**命令没问题，缺的是边**。
用 `describe_mvp_architecture` 看 `navigation` 列表，或在「MVP 架构」面板里看
「页面调度」有没有这条边。

另一种情况：模型变了但屏幕不变 —— 缺的是 `displayBinds`（模型字段 → 控件），
用 `describe_mvp_architecture` 看 `display` 列表。

## 5. 命令流

```
设计   EEZ Studio 改页面 / 事件 / Flow / 位图
导出   工具栏 </>  或  MCP export_mvp      # EEZ → IR（含位图转换）→ IR 校验 → 生成 C
编辑   「MVP 架构」面板 / MCP add_*        # 补 flows / bindings / commands / fields
生成   python -m core.cli generate <Project>
校验   python -m core.cli validate|check <Project>
构建   python -m core.cli build <Project> [--if-stale]
       # --if-stale：生成源文件内容哈希没变就跳过编译（省 ~20 秒）
       # 构建输出实时流到 stderr，Studio/MCP 可显示进度
仿真   F7 / 工具栏「SDL 仿真」/ MCP sim_start
导出   python -m core.cli export <Project> --out <dir>
```

## 6. 实现状态与验证

| 项 | 状态 |
|---|---|
| IR v1 Schema + 类型化模型 + 校验 | 已实现 `core/ir/` |
| AIDOGUI 转化层 | 已实现 `core/adapters/aidogui.py` |
| EEZ 转化层（TS，跑在 Studio/MCP 里） | 已实现 `packages/mvp-bridge/ir.ts` |
| EEZ Flow 图 → IR 导航边（`changeScreen` → flow） | 已实现 `packages/mvp-bridge/eez-project.ts::collectActionNavigations` |
| EEZ 变量表达式 → IR 显示绑定（`displayBinds[]`） | 已实现 `packages/mvp-bridge/ir.ts` + `core/generator.py`（生成 `mvp/view/view_display.c`） |
| EEZ 位图 → LVGL C 数组（`assets[]`） | 已实现 `packages/mvp-bridge/assets.ts`（复用 EEZ 的 `lv_img_conv_v9`） |
| EEZ 样式 → `lv_obj_set_style_*` | 已实现 `packages/mvp-bridge/styles.ts` + `core/styles.py` |
| EEZ 内置字体 → LVGL 内置字体（`lv_conf.h` 自动开字号） | 已实现 `packages/mvp-bridge/styles.ts` + `scripts/sync_project_conf.py` |
| EEZ 自定义 TTF 字体 → LVGL 字体 | **未实现**（IR 管道已通，缺 TTF → 字体转换器，见 §4.3） |
| 组件类型注册表（对齐 LVGL 官方属性命名） | 已实现 `core/ir/widgets.json` |
| 独立骨架模板 + 模板渲染器 | 已实现 `core/templates/`、`core/generator.py` |
| USER 块搬运（用户代码保留 / 生成部分刷新） | 已实现 `core/generator.py::splice_user_block` |
| 生成物物理分层 `mvp/{domain,model,presenter,view}/` + CMake 按层收集 + 陈旧文件清理 | 已实现 `core/layout.py`、`core/generator.py::_drop_stale()`、`engine/CMakeLists.txt`（S2） |
| UI 微调 → `mvp/view/ui_overrides.c`（原始导出树只读） | 已实现 |
| IR → LVGL C 页面树（无导入树的工程自动补） | 已实现 `core/ui_tree_generator.py` |
| 严格单向依赖 + 静态检查 + 纯 C 单测 | 已实现 `core/arch_check.py`、`engine/tests/test_presenter_headless.c` |
| 自有工程管理 / 统一 JSON CLI | 已实现 `core/project.py`、`core/cli.py` |
| 自包含 LVGL 组件包导出 | 已实现 `core/packager.py` |
| EEZ Studio 改造：导出 / IO 面板 / 独立 IO 窗口 / MVP 架构面板 / F7 | 已实现 `packages/mvp-bridge/` |
| MCP server（46 工具 / 6 组，含从零建设计与 `assert_state` 自验） | 已实现 `packages/mvp-bridge/mcp-server.ts` |
| PC SDL 仿真 / 管道协议 / 性能统计 | 已实现 `engine/host/main_sdl.c` |
| IO 表生成仍在 `scripts/gen_mvp.py` | **未搬迁**（`core/io_generator.py` 动态调用，最后一根反向依赖） |
| 真实 LVGL 控件样式 / 图片 / 字体进入 IR | 未实现（当前只有几何 + 文本） |

验证命令：

```
python -X utf8 -m unittest discover -s core/tests   # 24 项，含纯 C headless 单测
python -m core.cli check <project>                  # 依赖方向（按层目录扫描）
python -m core.cli layout <project>                 # 生成物架构图（层 ↔ 文件）
python -m core.cli build <project>                  # MinGW + SDL2（先 build 再 verify 基线）
node scripts/arch_baseline.mjs verify <project>     # 架构改造前后仿真行为一致
python -m core.cli export <project>                 # 导出并可用自身 CMakeLists 独立编译
cd eez-studio && node tools/mcp-smoke.mjs           # MCP 基础 + 导出生成
cd eez-studio && node tools/mcp-ai-smoke.mjs        # MCP AI 工具面
cd eez-studio && node tools/nav-smoke.mjs           # 事件流→跳页闭环
cd eez-studio && node tools/flow-smoke.mjs          # EEZ Flow 图 → IR 导航边
cd eez-studio && node tools/sdl-smoke.mjs           # SDL 管道
cd eez-studio && node tools/nadir9-mcp.mjs tools/fixtures/mcp-e2e.steps.json  # MCP 端到端
```

## 7. 已知问题

### 7.0 后续任务队列

| # | 任务 | 说明 | 状态 |
|---|---|---|---|
| 1 | **补充 MCP 的能力** | 从零建页面/控件/位图、读回控件树、改 IR、跑仿真、`assert_state` / `capture_screenshot` 自验。 | **已完成**：46 工具 / 6 组，`tools/fixtures/mcp-e2e.steps.json` 端到端回归全绿 |
| 2 | **优化导出的 MVP 代码架构** | 生成物的目录分层（domain/model/presenter/view 物理分层）、命名、职责边界要重做，以「易用性」为第一目标。**由用户把关架构**。 | 进行中：**S1（用户代码归位 `user/`）、S2（物理分层 + CMake 按层收集 + 陈旧文件清理）已完成**；S3 命名统一、S4 IO 表搬迁待做 |

> 任务 1 的必要性被实测确认：让一个 AI agent 参照设计稿实现一套嵌入式菜单时，
> 它卡住的第一步就是「MCP 建不出页面和控件」；补齐后已可从零建两页菜单并自验。

### 7.1 MCP 里构建失败（已修）

MCP SDK 的 `StdioClientTransport` 用 `getDefaultEnvironment()` 启动 server 进程，
Windows 下只继承 13 个环境变量，**不含 `PATHEXT`**。子 PowerShell 因此无法用裸名
发现 `cmake.exe`（`detect_env.ps1` 走绝对路径所以照常报 OK），`build.ps1` 第 22 行
`Get-Command cmake` 抛错 → rc=1 → `sim_start` 拒绝启动旧仿真器。

**已修**：`packages/mvp-bridge/kernel.ts::kernelEnv()` 显式补齐 `PATHEXT`
以及 `MINGW_HOME` / `CMAKE_HOME` / `SDL2_DIR`。

同一脚本还有第二个失败模式：仿真器正在运行时，`build.ps1` 末尾
`Copy-Item SDL2.dll` 会因文件被占用而报错，`$ErrorActionPreference="Stop"`
直接终止脚本 → rc=1。**待修**（构建前先停掉旧仿真器，或让 Copy-Item 容错）。

### 7.2 其它

- **普通 Run/Debug 按钮**仍是 EEZ 的 WASM runtime（读 `.eez-project`），与 SDL（读 IR）双轨并存
  ——只有 F7 / 「SDL 仿真」/ IO 面板的「启动 SDL」走我们的链路。
- **样式与字体已进 IR**（颜色/对齐/圆角/字号），SDL 画面已与设计基本一致；
  剩下的差异主要是 **EEZ 的运行时主题**（RUN 用 EEZ 自己的主题，SDL 用 LVGL 默认主题）
  和**自定义 TTF 字体**（见 §4.3）。
- **`PRESSED` / `RELEASED` 目前统一绑到 LVGL `CLICKED` 回调**（LVGL 侧只有
  `LV_EVENT_CLICKED` 一个落点）。
- **汉化**只覆盖主要操作路径；Electron 原生菜单、help HTML 未汉化。
- **`packages/instrument/`** 等仪表独立包未删。
- **`scripts/gen_mvp.py`** 仍被 `core/io_generator.py` 动态 import 生成 6 个 IO C 文件。
- **独立 IO 窗口**目前只读契约 + 触发事件，增删设备仍走 Studio 面板或 MCP。
- `core.io_generator` 生成的 IO 表以 legacy `ProjectScan` 结构为中介，
  IR → ProjectScan → C 有信息损失（`buttons` 靠 `startswith("btn_")` 猜、
  `round` 靠 `radius` 是否存在）。搬迁进 core 时应直接吃 IR。
- `sim_script.exe` 是无人值守 CSV 测试窗口，设计上不接受鼠标点击。
