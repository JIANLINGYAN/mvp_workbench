# 架构规格 v1（Architecture-first）

> 本文件是工程重构的**规范性文档**，优先于任何 UI、任何设计器、任何生成工具。
> 核心原则：**以代码框架为准**。页面只是输入，架构才是产品。

## 0. 目标

1. 减轻开发压力：任意 UI 工具产出 → 一次转化 → 可编译、可仿真、可测试的工程。
2. 减少耦合：严格单向依赖，Model / Presenter 可脱离 LVGL 单独编译与单测。
3. 快速集成：导出**自包含组件包**，不引入任何额外运行时依赖。
4. 可测试：同一份事件契约驱动 PC 仿真、IO 模拟、脚本测试。

## 1. 分层

```
L0  Source       外部工具产物（AIDOGUI 导出 C 树 / GUI Guider / 网页编辑器 / MCP 设计器）
                 只读，永不回写
L1  Adapter      转化层：Source → IR。每种工具一个 adapter，互不感知
L2  IR           中立工程模型（唯一真源，projects/<名>/project.json）
L3  Architecture 架构层：IR + 骨架模板 → C 代码（core/templates）
L4  Runtime      运行层：domain / model / presenter / nav+view / port
L5  Tooling      工作台：Tauri 统一前端 + Python 内核 CLI（headless）
L6  Export       导出：自包含 LVGL 组件包
```

### 1.1 转化层（L1）

- 唯一职责：`Source → IR`。禁止生成 C、禁止修改源文件、禁止读 IR 之外的项目状态。
- 接口：`core/adapters/base.py::SourceAdapter`，`detect(path) -> bool`、`convert(path) -> IRProject`。
- 本轮只实现 `aidogui`（AIDOGUI 导出 C 树）。`guider` 仅做接口占位，不实现。
- 解析器是**针对导出代码风格的正则扫描**，不是 AST；产物是 IR，因此后续换源不影响 L2 以下。

### 1.2 IR（L2）

- 文件：`projects/<名>/project.json`，`ir_version = 1`，由 `core/ir/schema.json` 校验。
- **唯一真源**：所有 UI 微调、事件流、IO 契约、导航策略都写在这里。
- 每个 widget 同时保存 `props`（当前值）与 `source_props`（导入时的原始快照）。
  微调改 `props`，生成器 diff 两者产出 `ui_overrides.c`，**原始导出树保持只读**。
- 兼容：`io.json` 继续存在，由 IR 单向同步导出，供旧 GUI / 旧脚本消费。
- **新导入 = 新项目**。不做重导入合并，不做 overlay 叠加，不做回写设计器。

### 1.3 架构层（L3）

- 骨架模板放在 `core/templates/*.tpl`，纯文本 + `${PLACEHOLDER}`，**不含 Python 代码**。
- `core/generator.py` 是唯一渲染器：`IR → C`。不解析源文件、不读 UI 状态。
- 生成物分两类：
  - **可再生成**（每次覆盖）：`app_cmd.*`、`app_model.h`、`app_nav_table.c`、`app_edges.c`、
    `view_bind.c`、`ui_overrides.c`、`app_io_*`、`io_*`、`mvp_meta.json`、`transitions.csv`
  - **用户代码**（永不覆盖）：`app_model.c`、`view_apply.c` 的 `MVP_USER_BEGIN/END` 块，
    以及 `projects/<名>/user/` 下的手写逻辑
- 严格单向依赖（见 §2）。

### 1.4 运行层（L4）

```
port/  →  view/(view_bind, view_apply, ui_overrides)  →  nav  →  presenter  →  model  →  domain
                         ↑ 只有这一层允许 include lvgl.h / ui.h / aidogui_objects.h
```

- `domain`：纯 C。`app_screen_id_t` / `app_cmd_t` / `mvp_edge_t` / `nav_unload_policy_t`。
- `model`：纯 C。状态 + `model_on_cmd()`。
- `presenter`：纯 C。command → model hook → navigator → view refresh。
  通过 `mvp_hooks.h` 的**纯 C 函数指针接口**调用 nav / view，测试时链接 stub。
- `nav` + `view`：允许依赖 LVGL 与导入的 UI 树。
- `port`：SDL2（PC）/ 用户板级（不在本工程实现）。

**硬规则**：`domain` / `model` / `presenter` 中任何文件出现 `lvgl.h`、`ui.h`、
`aidogui_objects.h`、`lv_obj_t` 即为架构违规，由 `core/arch_check.py` 静态检查。

### 1.5 工作台（L5）

- 统一前端：Tauri（Rust 壳 + WebView），**不是浏览器打开**，不再使用 Qt / Tk 作为主界面。
- 后端：Python 内核 `python -m core.cli <command> --json`，Tauri 通过 sidecar 进程调用，
  以 JSON via stdin/stdout 通信。不引入 HTTP 服务、不引入 Node 后端。
- 保留能力：事件流编排、页面预览、PC 仿真控制、IO 模拟、测试面板。
- 新增能力：UI 微调编辑器（Canvas + 属性面板，直接编辑 IR 的 `props`）。

**关于开源 UI 编辑器**（调研结论）：
- `lvgl/lvgl_pro`（原 `lvgl_editor`）：编辑器本体闭源商业软件，仓库只有
  `docs/ examples/ tutorials/ lvgl_widgets_xml/ CLI`，无法挪用；
  其中 `lvgl_widgets_xml/v9.x` 的 widget 属性清单作为组件注册表的数据参考。
- `eez-open/studio`：GPL-3.0、Electron 单体应用，直接挪用会带来许可证传染，
  且不是可嵌入网页组件；仅借鉴其节点连线交互范式。
- 结论：**自研轻量微调编辑器**，基于 IR、零许可证风险、与 Tauri 前端天然统一。
  组件类型注册表对齐 LVGL 官方属性命名，预留 LVGL-Emscripten 真实渲染预览接口。

### 1.6 导出（L6）

- `core/packager.py` 产出 `dist/<Project>-ui-bundle/`：
  - `lvgl/`：**工程所使用的原始 LVGL 版本完整源码**（不改动）
  - `ui/`：导入并适配后的 UI C 树 + `mvp/` 生成骨架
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
  adapters/     base.py / aidogui.py / guider.py
  templates/    *.tpl（纯文本骨架模板）
  generator.py  IR → C
  io_generator.py  IR fields/inputs/outputs → IO 表
  project.py    项目创建 / 载入 / 保存 / io.json 同步
  packager.py   导出组件包
  arch_check.py 依赖方向静态检查
  cli.py        统一入口（import / generate / export / inspect / validate / check）
  tests/        Python 回归测试
projects/<名>/  自有工程文件（入库）
  project.json  IR 唯一真源
  io.json       兼容视图（由 IR 生成）
  user/         手写逻辑
  ui/           导入的原始 C 树（只读）
  mvp/          生成物
  build/        构建产物
engine/         C 运行时 + SDL2 宿主 + CMake（保留并做分层改造）
app/            Tauri 统一桌面端
scripts/        旧脚本（legacy，保留兼容）
desktop_app/    旧 Qt/Tk 工作台（legacy，保留兼容，不再作为主界面）
```

## 4. 命令流

```
导入   core.cli import <source-dir> --name <Project>   # adapter → project.json（新项目）
编辑   Tauri 前端直接改 project.json（IR）
生成   core.cli generate <Project>                     # IR → mvp/*.c + io.json
校验   core.cli validate / check <Project>              # Schema + 依赖方向
仿真   scripts/build → sim_sdl / sim_script             # 保持不变
导出   core.cli export <Project> --out <dir>            # 自包含组件包
```

## 5. 兼容与回归基线

- 4 个既有样例工程（ComplexHMI / SnakeHandheld / lift6 / WATCH，当前 active = WATCH）
  全程保持 `Build + Run Sim + Run Script` 可用。
- 旧 `scripts/gen_mvp.py`、`desktop_app/`、`scripts/*.bat|ps1|sh` 保留不动，
  新内核与旧流水线输出**同一套 C API**，可逐项对比切换。

## 6. 实现状态与验证

| 项 | 状态 |
|---|---|
| IR v1 Schema + 类型化模型 + 校验 | 已实现 `core/ir/` |
| AIDOGUI 转化层（4 个样例全部通过） | 已实现 `core/adapters/aidogui.py` |
| GUI Guider adapter 接口占位 | 已实现（显式抛 `UnsupportedSourceError`） |
| 组件类型注册表（对齐 LVGL 官方属性命名） | 已实现 `core/ir/widgets.json` |
| 独立骨架模板 + 模板渲染器 | 已实现 `core/templates/`、`core/generator.py` |
| UI 微调 → `ui_overrides.c`（原始导出树只读） | 已实现 |
| 严格单向依赖 + 静态检查 + 纯 C 单测 | 已实现 `core/arch_check.py`、`engine/tests/test_presenter_headless.c` |
| 自有工程管理 / 统一 JSON CLI | 已实现 `core/project.py`、`core/cli.py` |
| 自包含 LVGL 组件包导出 | 已实现 `core/packager.py` |
| Tauri 统一桌面端 + 七个工作面板 | 已实现 `app/`（前端 `tsc` + Vite 构建通过） |
| PC SDL 仿真 / 脚本回归 | 已实现，构建与管道响应验证通过 |

验证命令：
```
python -m unittest discover -s core/tests     # 15 项，含纯 C headless 单测
python -m core.cli check <project>            # 依赖方向
python -m core.cli build <project>            # MinGW + SDL2
python -m core.cli export <project>           # 导出并可用自身 CMakeLists 独立编译
cd app && npm run build                      # TypeScript 严格检查 + Vite
```

桌面端需要 Rust/cargo 才能 `npm run tauri:dev` / `tauri:build`；Python 内核由 Tauri
以子进程方式调用（`kernel(args, stdin?) -> JSON`），无 HTTP 服务、无 Node 后端。

## 7. 已知问题（不阻塞架构，后续按层修）

- **`sim_script.exe` 是无人值守 CSV 测试窗口**，设计上不接受鼠标点击；在 WATCH /
  ComplexHMI 等大工程上 CSV 遍历耗时长，窗口表现为"无响应"。可交互的是
  `sim_sdl.exe`（Run Sim）。已通过 gdb 确认 WATCH 的 SDL 主循环可持续正常运行
  （fps 150~170、`STATE`/`STAT` 正常输出）；退出清理阶段的 `0xC0000005` 与
  AIDOGUI 导出树的销毁回调有关，属源工程侧问题，后续在 View/Port 层处理。
- `sim_script` 在 WATCH/ComplexHMI 上的 17 个 `FAIL`、以及 SnakeHandheld 上的
  3 pass / 17 fail，均为 **git HEAD 基线已有行为**（A/B 实测两版一致），与本次重构无关。
- WATCH 自带的 `lvgl-chart-arithmetic.patch` 此前未应用到 `engine/vendor/lvgl`；
  现由 `scripts/apply_lvgl_patches.py` 在每次构建幂等应用（`build.ps1` 已接线）。
- IO 运行时的交互式注入（`CMD`/`SET` 管道）在工作台前端尚未接到按钮上，
  契约编辑已可用；后续在 Tooling 层补 `sim-io` 命令即可，不需要动 IR / 生成器 / 运行层。
