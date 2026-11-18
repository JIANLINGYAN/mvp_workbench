# MCP 使用与能力边界指南（给接手测试的 AI）

本文件是**给 AI 看的**：说明如何通过 MCP 在 EEZ Studio 工作台里从零实现一套
嵌入式小屏菜单，并明确当前能力的真实边界。界面内也有同一份说明的精简版
（工具栏 `?` / Help → MCP 使用说明 / View → Settings → MCP Server）。

---

## 1. 连接方式和配置

MCP server 是 **`node EEZ-Studio-MVP/resources/app/build/mvp-bridge/mcp-server.js`**，
协议为 **stdio JSON-RPC**（`StdioServerTransport`），server 名 `eez-mvp-bridge`。
**没有 HTTP 端口、没有 URL、没有 WebSocket**，不要在 IDE 里填地址或试 `curl`。
诊断日志只写 stderr，不污染协议流。

IDE 配置（把 `<解压目录>` 换成本包根目录，注意用正斜杠）：

```json
{
  "mcpServers": {
    "eez-mvp": {
      "command": "node",
      "args": ["<解压目录>/EEZ-Studio-MVP/resources/app/build/mvp-bridge/mcp-server.js"]
    }
  }
}
```

| 前提 | 说明 |
|---|---|
| Node.js 18+ | 仅 MCP server 需要；EEZ Studio 界面用自带 Electron |
| Python 3.10+ | 命令 `python` 需在 PATH；否则在配置里加 `"env": {"MVP_PYTHON": "<python.exe 绝对路径>"}` |
| `MVP_WORKBENCH_ROOT` | 便携版导出 / F7 / MCP 定位 `core/cli.py` 用；双击 `START-EEZ-MVP.bat` 会自动设置。从 IDE 拉起 MCP 时，server 会自动向上查找 `core/cli.py` 定位根目录，通常无需显式设置 |
| toolchain / LVGL | 随包，`kernel.js` 自动推导 `MINGW_HOME` / `CMAKE_HOME` / `SDL2_DIR` |

连上后先调 `kernel_info`，确认 `kernelPresent: true`。

## 2. 工具面：58 个 / 7 组

| 组 | 数量 | 代表工具 |
|---|---|---|
| 读设计 | 13 | `kernel_info`, `list_projects`, `get_project`, `get_page`, `get_widget`, `get_flow`, `get_io_contract`, `get_io_panel`, `get_mvp_ir`, `get_architecture`, `describe_mvp_architecture`, `list_io_devices`, `list_bitmaps` |
| 改设计文件 | 14 | `create_project`, `create_page`, `delete_page`, `create_widget`, `delete_widget`, `set_widget_props`, `set_widget_style`, `set_screen_style`, `reorder_widget`, `create_bitmap`, `delete_bitmap`, `import_font`, `set_io_contract`, `add_io_device` |
| 改 IR（架构） | 7 | `add_mvp_command`, `add_navigation`, `bind_widget_event`, `expose_model_field`, `add_mvp_flow`, `add_display_bind`, `set_screen_menu` |
| 导出与仿真 | 6 | `export_mvp`, `run_sim`, `sim_start`, `sim_send`, `sim_log`, `sim_stop` |
| 验证（状态 + 像素） | 7 | `assert_state`, `capture_screenshot`, `render_frames`, `compare_images`, `compare_screens`, `capture_editor_canvas`, `render_reference` |
| 声明式布局（XML） | 5 | `layout_reference`, `get_layout_xml`, `lint_layout_xml`, `apply_layout_xml`, `create_project_from_layout` |
| IO 驱动 | 5 | `emit_io_event`, `set_sensor_value`, `run_io_scenario`, `observe_state`, `io_dispatch` |

每个工具的参数见 [MCP-TOOLS.md](MCP-TOOLS.md)（由 `tools/gen_mcp_tools.mjs` 从 server 的
`listTools()` 自动生成，是权威清单）。JSON 入参同时接受对象与字符串形式。

### 2.1 两条构建通道，按擅长选

| | 逐项工具 | 声明式（推荐给模型） |
|---|---|---|
| 入口 | `create_widget` / `set_widget_props` / `set_widget_style` | `get_layout_xml` → 改 XML → `apply_layout_xml` |
| 结构 | 一次一个控件、一个属性 | 一份文档描述整页（嵌套 + 绘制顺序） |
| 错误发现 | 改完看不出来 | `lint_layout_xml` 直接指出拼错的属性（带建议） |
| 适合 | 微调一个坐标/颜色 | 从零画一页、整页重写 |

两条通道写同一份 `.eez-project`，导出走同一个 `exportMvpFromStudio()`。
词表（元素名 / 节点属性 / 样式属性）不用背：`layout_reference` 现取；
上百页的文档用 `get_layout_xml { out_file }` 落盘、`apply_layout_xml { file }` 读盘。

## 3. 从零做一页：两条推荐顺序

### 3.1 声明式（模型更擅长，先试这个）
```
1  kernel_info
2  layout_reference                    # 读词表：元素名 / 节点属性 / 样式属性（一次）
3  create_project_from_layout {
       path: "<temp>/probe.eez-project",
       xml:  "<ui width=\"160\" height=\"120\" dark-theme=\"true\">…</ui>"
   }                                   # 设计 + IR + C 一次到位
4  render_frames      { name, screens: ["HOME"] }     # 精确像素帧
5  compare_screens    { name, render: true }          # 与参考图逐像素对比（有参考图时）
6  read regions[].shift / hint  →  改 XML
7  apply_layout_xml   { path, xml, mode: "patch" }    # 落盘 + 自动重导出
8  render_frames / compare_screens 再验一次
```
已存在的工程把第 3 步换成 `get_layout_xml { path }`，改完再 `lint_layout_xml` → `apply_layout_xml`。
只改一个控件就写一行片段（`mode: "patch"`）：

```xml
<ui><screen name="RIDE"><label id="clock" text="09:15"/></screen></ui>
```

### 3.2 逐项（微调 / 局部补丁）
```
1  kernel_info
2  create_project  { path: "<temp>/probe.eez-project" }   # 默认 LVGL 9.3.0
3  create_page     { path, name: "HOME" }              # 可再加第二页
4  create_widget   { path, page, type: "label", x,y,w,h, ... }
   create_widget   { ..., type: "obj" }                # 焦点框 / 行容器
5  set_widget_props / set_widget_style / set_screen_style
6  create_bitmap   { path, name, png: "data:image/png;base64,..." }   # 可选
7  add_mvp_command { id: "UP" | "DOWN" | "PUSH" | "BACK" | ... }
   add_navigation  { from, on, to }                   # 命令 → 页面调度边
   bind_widget_event{ screen, widget, command }
   add_display_bind { screen, widget, field, prop }   # 模型字段 → 控件
   set_screen_menu { screen, menu }                   # 菜单：行 / 焦点 / 滚动 / 值
8  export_mvp      { path }                           # 设计 → IR → 纯 C MVP 骨架
9  run_sim / sim_start                                # 编译并启动 SDL 仿真
10 sim_send        { line: "CMD DOWN" } ...           # 驱动菜单
11 assert_state    { expect: { screen: "HOME", level: "1" } }
   capture_screenshot  / render_frames / compare_images   # 尺寸、像素、差异定位
12 sim_stop
```

菜单通用行为（UP / DOWN / PUSH / BACK 的焦点、滚动、进入调整态、值增减）
由生成器产出 `mvp/model/menu_behaviour.c`；按键命令可在 IR 的
`screen.menu.up_command / down_command / push_command / back_command` 声明，
缺省为 `UP / DOWN / PUSH / BACK`，未声明的命令映射成 `APP_CMD_NONE`。
`model_on_cmd` 先调 `mvp_menu_handle()`，未消费的命令才落到 `user/app_model_hooks.c`。

`create_project` 默认写 LVGL **9.3.0**（与 Studio 向导一致），可用 `lvgl_version`
选 `8.4.0 / 9.2.2 / 9.3.0 / 9.4.0 / 9.5.0`。它写出的工程骨架、页面与控件默认值
和 Studio 界面新建的完全相同；导出前 `normalizeDesignProject()` 还会再补齐一次，
所以 MCP 建的页面与手绘页面导出结果一致。

仿真管道协议（需 `AIDOGUI_SIM_PIPE=1`，MCP 已自动设置）：
`CMD <名>` / `SET <字段> <值>` / `GOTO <页面>` / `SNAP <png>` / `STATE?` / `TAP` / `QUIT`。
`GOTO` 按名直接切页（可渲染任意页，不必先走一遍导航图）；`SNAP` 让 LVGL 把当前屏幕
软件渲染成 `SCREEN_WIDTH × SCREEN_HEIGHT` 的 PNG，是像素对比唯一可信的来源。
`assert_state` 会等待状态稳定，不要用固定 sleep 拼时序。

## 4. 必须遵守的架构红线

1. `project.json` 是**唯一真源**。C 代码全部由 IR 生成，**不要手写 C 硬做界面**。
2. 用户代码唯一落点是 `projects/<名>/user/`，生成器永不覆盖。
3. EEZ 的 Flow 用于事件流编排（页面级 `userPages[].components + connectionLines`
   优先，动作级 `data.actions[]` 补充），但生成物必须是本工作台的 MVP 纯 C 骨架，
   **不是 EEZ 导出格式**，也不含 EEZ 的 C++ flow 运行时。
4. 严格单向依赖 `port → view → nav → presenter → model → domain`；
   只有 view/nav/port 可 include LVGL，`python -m core.cli check <名>` 静态强制。
5. 样式与字体必须还原：不要为了跑通用 C 骨架而丢掉 `set_widget_style` 的结果。

### 4.1 画 Flow 的三条硬约束（写之前先读）

这些是 EEZ Flow 运行时的语义，违反后**画布能画出来、但一运行就报错**：

| 约束 | 违反的后果 | 正确做法 |
|---|---|---|
| `InputActionComponent` 是**被调用动作的输入端口**，不是触发器 | 运行时中断：`No parentFlowState in Input` | 页面级触发用**屏幕节点 + 事件**（`eventHandlers`）或 widget 的事件引脚，不要拿 InputAction 当起点 |
| 连线 `output` 只有 `"@seqout"` 会被编码成序列输出，其它名字都当**数据属性引脚** | 连线不触发，或取到空值 | 顺序流一律 `output: "@seqout"`、`input: "@seqin"`；命令名放连线 `description`，不要塞进 `output` |
| 页面 Flow 与页面设计**共用同一块画布** | Flow 节点盖住页面控件，看不清设计 | 生成节点时排在**页面右侧**（`x >= page.width + gap`），不要从 (0,0) 开始铺 |
| `SCREEN_LOAD_START` 是**每次屏幕加载都跑**的生命周期事件，不是"按键" | 拿它做导航边的起点 = 页面一出现就跳走：RIDE→…→RIDE 死循环，执行队列塞满，预览不停乱跳 | 导航边**不要**建页面级连线。命令来自设备层（`KnobDash.io.json` 的外设 → `mvp_send_cmd()`）；设计侧只保留 `description` 标记的 changeScreen 节点，供画布展示与 IR 往返 |

### 4.2 命令引脚：让 Studio 内置运行时也能接命令

Studio 的“运行 / 调试”跑的是**内嵌 WASM 模拟器**，它没有 SDL 进程，也就没有管道。
要让虚拟外设在这种模式下同样可用，MVP 的导航节点必须暴露一个**命令引脚**：

```
mvp:nav:<页面>.<命令>   (LVGLActionComponent)
  customOutputs: [ { name: "mvp:cmd:<命令>" } ]   ← 命令引脚（可注入）
  customInputs : [ { name: "@seqin" } ]
  actions      : [ changeScreen → 目标页 ]
  连线: mvp:cmd:<命令> ──@seqin──> 节点自身   ← 自连 = “收到命令就跑本节点”
```

Studio 侧 `WasmRuntime.executeMvpCommand(page, command)` 会把一个值传播进这个引脚，
与 widget 事件用的是**同一套机制**（`flowPropagateValueLVGLEvent`）。

### 4.3 触摸 / 事件流：两条入口，同一导航节点

EEZ「运行 / 调试」与 MVP/SDL 仿真走的是**同一批** `mvp:nav:*` 导航节点，但入口不同，
两条都必须保持可用：

| 入口 | 谁用 | 怎么接到导航 |
|---|---|---|
| Widget 事件（如 `CLICKED`） | Studio 运行/调试里人手点 LVGL 画面 | 控件事件引脚 → 导航节点的 `@seqin`（`bind_widget_event` / EEZ Flow 连线） |
| `mvp:cmd:<CMD>` 命令引脚 | MVP/SDL 与虚拟 IO 控制台 | `CMD <NAME>` → `executeMvpCommand` / `mvp_send_cmd` 注入同一节点的 `mvp:cmd:<NAME>` |

产品分工：

- **运行 / 调试**：看 LVGL 内部（翻页、事件流是否对）。画面全宽可点；虚拟外设不在这里。
- **SDL 仿真**（工具栏「SDL 仿真」/ F7）：拉起独立「虚拟 IO 控制台」——加删外设、点事件、跑场景、看 M 层状态与日志。IO 面板属于这条工作流。

MCP 的 `add_navigation` / `export_mvp` / `bind_widget_event` 已按上述规则生成与自检；手写
`.eez-project` 或写新的生成逻辑时按同一规则。`export_mvp` 还会修复旧数据里的悬空
`useStyle` 引用与非法的 InputAction 触发节点。


### 4.4 演示逻辑开关（上位机可切换）

示例工程自带一段**台架演示代码**（车速漂移、本地时钟、软件调光），目的是让 UI 在桌面上动起来。
接真实产品时这些必须让位于外部信号，所以它有一个开关：

| 开关 | 效果 |
|---|---|
| demo.simulation = true（默认） | 编译进演示逻辑，UI 自己会动 |
| demo.simulation = false | 演示逻辑被裁掉，只接受外部赋值（板子 / IO 控制台驱动） |

三个入口操作同一个开关：

- **虚拟 IO 控制台**：工具栏「演示逻辑」勾选框 +「应用并重编译」——写契约后自动重新导出、编译、重启仿真；
- **MCP**：set_demo_mode { path, simulation }，随后 export_mvp + uild；
- **契约文件**：<工程>.io.json 的 demo.simulation。

链路：demo.simulation → project.json 的 demo → 生成的 mvp_config.h 里的
MVP_DEMO_SIMULATION 宏 → user/app_view_hooks.c 用它包裹演示函数。
关掉后二进制约小 2KB，且 UI 不再自己变化，全部由外部 CMD / SET 驱动。

## 5. 真实能力边界（避免误判为 bug）

| 能力 | 状态 |
|---|---|
| 从零建 `.eez-project`、页面、控件、位图、样式 | ✅ 已实现（`create_*` / `set_*`） |
| 读回控件树 / Flow 图 / IR / 架构 | ✅ 已实现 |
| 改 IR 命令、导航边、绑定、菜单、模型字段 | ✅ 已实现 |
| 导出 → 生成 C → 构建 → SDL 仿真 → 状态断言 → 截图 | ✅ 已实现闭环 |
| 声明式整页布局（XML）读 / 写 / 校验 / 建工程 | ✅ 已实现（`get_layout_xml` / `lint_layout_xml` / `apply_layout_xml` / `create_project_from_layout`） |
| 精确像素帧（LVGL 软件快照，非窗口截图） | ✅ 已实现（`/SNAP`、`render_frames`、`capture_screenshot`） |
| 逐像素对比报告（差异量 / 区域 / 位移 / 控件归因 / 三联预览） | ✅ 已实现（`compare_images` / `compare_screens`） |
| HTML 原型 → 参考图（精确视口） | ✅ 已实现（`render_reference`，无头 Edge/Chrome） |
| **编辑画布 PNG 的自动导出** | ✅ 已实现（`capture_editor_canvas` 无头拉起便携版 Studio，逐页 1:1 渲染到 `shots/canvas`） |
| 内置字体 `MONTSERRAT_n` → LVGL 内置字体（构建自动开字号） | ✅ 零转换 |
| 图片 → LVGL C 数组（复用 EEZ `lv_img_conv_v9`） | ✅ IR 只存 `assets[]` 引用 |
| 两级 Flow 导航翻译（页面级优先） | ✅ 已实现 |
| **自定义 TTF 字体转换器** | ✅ 已实现（`tools/tymphany-fonts.py` 用包内 `lv_font_conv` 把 TTF 转成 `ui/fonts/ui_font_<名>.c`；设计里把 `text_font` 写成该名字即进 IR 的 `kind="file"`，`assets.h` 自动 extern、CMake 自动链入）。`styles.py` 不再丢弃 `ui_font_*` |
| **`SNAP` 只截页面根** | ✅ 已修：现在先截活动屏幕，再把 `lv_layer_top()`（HUD / 调光层 / overlay）按 source-over 合成进去；`GOTO` 后也会先 `mvp_view_refresh`，避免整页还是上一页的 HUD |
| **HTML 多页原型的参考图** | ⚠️ `render_reference` 的 `html` 是文件路径，**不能带 `?page=`**。做法：为每个页面生成一份 1:1 的 harness 文件（见 `tools/tymphany-refs.mjs --emit <dir>`），再逐个渲染 |
| **页面根容器默认不可滚动** | ✅ 生成器对每个 screen root 关掉 `LV_OBJ_FLAG_SCROLLABLE` 与滚动条。以前只要有一个 label 越过右边缘，LVGL 就会在页面底部画一条 160×4 的横向滚动条（参考原型是 `overflow:hidden`）。需要滚动的列表请自己建一个 `obj` 容器，别指望 screen 本身 |
| **行图标（菜单行右侧位图）** | ✅ 约定：给某行加一个 id 为 `rN_a` 的 `image` 控件，`core/generator.py` 会把它和该行的 label/value 一起滚动、一起按可见窗口隐藏。用它可以放内置字体没有的字形（例：Tymphany 的 6×5 实心箭头 `▸`） |
| **`userWidgets[]`（自定义组件）进 IR** | ❌ 完全不进 IR |
| **把 `project.json` 反灌回 EEZ 设计器** | ❌ 无此通道，数据流单向 `设计 → IR`。设计文件是 `.eez-project` |
| **HTTP / 端口形式的 MCP** | ❌ 设计上不存在，只有 stdio |
| `Titillium Web 14` 字形还原 | ⚠️ 比 Montserrat 14 窄约 18%；窄屏行文字优先 `MONTSERRAT_12`，`›` 用 ASCII `>` |
| 小屏（如 160×128）建议字号 | `MONTSERRAT_10 / _12 / _14` |

### 5.1 像素验证的最小闭环（“像不像”）

三条精确像素来源，都是同尺寸 8-bit RGBA，可直接相减：

| 来源 | 怎么来 | 路径 |
|---|---|---|
| reference | `render_reference`（HTML，支持 `query`，也可 `queries: [...]` 批量）或直接放 PNG | `shots/reference/<page>.png` |
| canvas | `capture_editor_canvas`（无头 Studio 的 LVGL 画布，`pages` 可限定） | `shots/canvas/<page>.png` |
| sdl | `render_frames`（LVGL 软件快照 `/SNAP`，不是窗口截图） | `shots/sdl/<page>.png` |

```jsonc
render_reference { html: "ref.html", query: "page=mainMenu",
                   out: "projects/<名>/shots/reference/mainMenu.png", width: 160, height: 128 }
compare_screens  { name: "<名>", render: true }        // 先出精确帧：reference ↔ sdl
compare_images   { a, b }                              // 任意两图；可传 boxes 做控件归因
capture_editor_canvas { name: "<名>", pages: ["mainMenu"] }   // 编辑器侧
compare_screens  { name: "<名>", source: "canvas", baseline: "sdl" }   // 编辑 ↔ SDL
apply_layout_xml { path, file: "layout.xml", mode: "patch" }           // 改完再验
```

报告（`shots/diff/<page>.json`）：`diff_ratio`、`mean_abs_diff`、`diff_bbox`、
`regions[].shift`（`content shifted (+2,-1) px`）、`regions[].hint`、`boxes[]`（控件级归因）、
`grid`、`background`、`notes[]`；预览图是“参考 | 当前 | 差异三联”。

- **编辑 vs SDL**：实测 KnobDash/RIDE 差 8.76%，根因是编辑器画布渲染页面根时用 LVGL 主题色、
  没吃设计里的 `bg_color`（SDL 侧正确）。这条链看 `boxes[]` 判断内容是否一致，
  `notes[]` 里的 `dominant background differs` 就是这类系统性底色差。
- 参考图字体与 LVGL 字体必然不同（文字区稳定有差异，看趋势）；台架演示逻辑会让帧随时间变化，
  比对前用 `set_demo_mode { simulation: false }` 或用 `render_frames` 的 `--line "SET clock 0"` 钉住。
- **大批量**：`render_frames` 默认不把每帧 STATE 塞进返回值（76 页从 1.8 MB 降到 ~20 KB），
  需要时 `include_state: true`。布局 XML 上百页有 200 KB 以上：用 `get_layout_xml { out_file }`
  落盘、编辑文件后 `apply_layout_xml { file }`，不要把 XML 塞进 tool 参数。
- 自检：`python tools/vision-selftest.py [--editor <名>]`（编解码 / 位移 / 缺控件 / 尺寸 / 原生 SNAP / 画布导出）。

## 6. 工具改了之后

MCP 工具的源码在 `eez-studio/packages/mvp-bridge/*.ts`，便携版 Studio 跑的是
`EEZ-Studio-MVP/resources/app/build/mvp-bridge/` 里的编译产物。改完必须同步，否则界面里
还是旧行为：

```powershell
scripts\sync-bridge.ps1        # npm run build-src + 同步到便携版
# 本机被 ExecutionPolicy 挡住 npm 时，可直接用：
#   cd eez-studio; node node_modules\typescript\bin\tsc   # 再拷贝 build/mvp-bridge/*.js
python tools\layout-roundtrip.py KnobDash   # 布局 XML 往返必须逐字节不变
python tools\vision-selftest.py             # 像素模块自检
node tools/design-parity.mjs KnobDash       # 设计 ↔ IR ↔ C 一致性（266 项）
```

`set_widget_style` 支持 part 级样式（`part: "INDICATOR"` 等，写进设计文件的
`localStyles.definition.<PART>.<STATE>`），弧线控件用 `min/max/value/bg_angles/start_angle/
end_angle/use_angle/rotation/knob` 这些设计属性；`add_navigation` / `add_mvp_command` 会同时把
导航写进 EEZ Flow（`components` + `connectionLines`），所以在 Studio 的 Flow 面板里能直接看到，
`export_mvp` 再从 Flow 反推 IR，往返不会丢边。

板端交付有三种入口，GUI 与工具面保持一致（不再是只有 CLI 才知道）：

| 入口 | 用法 |
|---|---|
| Studio 工具栏 **Export MVP C** | 设计 → IR → 生成 C 骨架（默认导出，等同于 `export_mvp` 不带 mode） |
| Studio 工具栏 **Export MVP bundle** | 弹框选 `portable` / `full`，产出可分发产物 |
| CLI / MCP | `python -m core.cli export <名> --portable --out ...`；MCP 见下 |

```powershell
python -m core.cli export <名> --portable --out dist\portable
# 或在 MCP 里一步到位（IR + 生成 + 打包）：
#   export_mvp { path, mode: "portable" }   板端可移植组件
#   export_mvp { path, mode: "full" }       自包含 PC 仿真包
#   export_mvp { path }                     只重建 IR 与 C 骨架（默认，行为不变）
```

产物没有 LVGL/SDL/host，带 `mvp/mvp_app.h`（`mvp_init` / `mvp_tick` / `mvp_send_cmd` /
`mvp_set_var`）与 `INTEGRATION.md`；`tools\verify-portable.ps1` 会只用 LVGL 编译并在无窗口下
跑通 9 条跳转。

## 7. 排错

| 现象 | 处理 |
|---|---|
| `MVP kernel not found` | 设 `MVP_WORKBENCH_ROOT=<包根>`（含 `core/cli.py`），或用 `START-EEZ-MVP.bat` 启动 |
| `cmake / python not found` | 确认包内 `toolchain/` 完整、`python` 在 PATH；MCP 会自动注入 `MINGW_HOME` / `CMAKE_HOME` / `SDL2_DIR` / `PATHEXT` |
| `tools/list` 为空 | 在 `eez-studio/` 跑 `npm run build-src`（**不要**用 `npm run build`，会删 `build/`）；包内已预编译 |
| EEZ Studio 打不开工程 | 只能打开 `.eez-project` 单文件；用 `START-EEZ-MVP.bat <路径>` 或在 Studio 里 Ctrl+O 打开 `projects/<名>/<名>.eez-project` |
| 仿真器正在运行时 `build.ps1` 报文件占用 | 已加容错：staging 失败只告警，不影响构建结果 |
| 点了按钮没反应 | 命令派发了但没有调度边，presenter 走 `(stay, model only)`；用 `add_navigation` 补边 |

## 8. 第一个工程

仓库自带一个示例工程 [`projects/KnobDash`](projects/KnobDash/README.md)：160×120 三页旋钮仪表，
62 个控件全部由 MCP 从零生成，`mcp-steps/` 里保留了可重放的调用序列，可直接当模板抄：

```
kernel_info → create_project → create_page → create_widget ×N
           → export_mvp → expose_model_field / add_mvp_command / add_navigation
           → set_screen_menu / add_display_bind → generate → build
           → sim_start → emit_io_event / sim_send → assert_state → capture_screenshot
```

手工做法：先按 §3 的顺序建一个最小工程（一页 + 一个 label + 一个导航边），跑通
`export_mvp → run_sim → assert_state` 后再扩展。完成后工程保留在 `projects/<名>/`，可直接用
`START-EEZ-MVP.bat projects/<名>/<名>.eez-project` 打开继续手绘。
