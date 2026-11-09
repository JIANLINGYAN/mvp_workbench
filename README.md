# AIDOGUI MVP Workbench

[简体中文](#简体中文) | [English](#english)

A desktop workbench that turns **AIDOGUI Designer** exports into real,
MVP-architected LVGL projects: import → simulate → design I/O flows →
auto-generate Model/Presenter code → orchestrate tests → port to hardware.

> The bridge between "what the UI designer exports" and "what runs on your device".

> **v2 架构优先重构（2026-11）**：核心不再是 UI 工具，而是 `转化层 → IR → 骨架模板 → C` 这套代码框架。
> 完整规范见 [ARCHITECTURE.md](ARCHITECTURE.md)。原 Qt/Tk 工作台与 `scripts/gen_mvp.py` 保留为 legacy 兼容，
> 新主界面是 Tauri 统一桌面端（本地 WebView，不用浏览器）。
>
> | 层 | 位置 | 职责 |
> |---|---|---|
> | L1 转化层 | `core/adapters/` | AIDOGUI 导出 C 树 → 中立 IR；GUI Guider 留接口 |
> | L2 IR | `projects/<名>/project.json` + `core/ir/schema.json` | 唯一真源，UI 微调/事件流/IO 契约都在这里 |
> | L3 架构层 | `core/templates/` + `core/generator.py` | 纯文本骨架模板 → C，严格单向依赖 |
> | L4 运行层 | `engine/app/runtime/` | domain/model/presenter 纯 C，nav/view/port 才依赖 LVGL |
> | L5 工作台 | `app/`（Tauri + TS） | 项目、UI 微调、事件流、预览、仿真、IO、测试 |
> | L6 导出 | `core/packager.py` | 自包含 LVGL 组件包，生成代码零额外依赖 |
>
> 常用命令（全部返回 JSON，Tauri 通过它调用内核）：
> ```
> python -m core.cli import engine/ui_import/WATCH --name WatchV2
> python -m core.cli generate WatchV2
> python -m core.cli check WatchV2          # Schema + 依赖方向
> python -m core.cli build WatchV2
> python -m core.cli export WatchV2
> python -m unittest discover -s core/tests # 回归测试
> cd app && npm install && npm run build    # 构建前端 dist（EXE 内嵌它）
> ```
>
> **本机开箱使用**：直接双击 `app/src-tauri/target/release/aidogui-mvp-workbench.exe`。
> 不需要启动 HTTP 服务、Vite 或任何常驻后台进程；窗口通过 JSON IPC 按需拉起
> `python -m core.cli` 子进程。唯一运行前提是系统 PATH 能找到 Python 3.11+（本机已具备）。
> 同目录的 `WebView2Loader.dll` 需与 EXE 放在一起。
>
> 重新编译：`cd app && npm run build`，再 `cd app/src-tauri && cargo build --release`。
> Windows GNU 目标需要把仓库自带的 `toolchain/mingw64/bin` 加入 PATH（提供 `windres`）。
> `custom-protocol` 已设为默认 feature，EXE 加载内嵌前端而不是 Vite dev server。
>
> 已验证：4 个导出工程 IR 转化、15 项内核测试（含 **Presenter 无 LVGL 纯 C 单测**）、
> 自有工程 CMake 构建、SDL 仿真管道响应、导出包独立 CMake 编译（rc=0）、
> release EXE 双击启动（窗口 + 内嵌前端 + Python 内核 IPC）。

## 简体中文

### 这是什么

AIDOGUI 设计器导出的是"所见即所得"的 LVGL UI 代码：没有架构分层、无法脱离真机测试、
业务与 UI 纠缠。本工作台把它变成一个可仿真的 MVP 工程：

```
AIDOGUI 导出 ──导入──▶ MVP 骨架自动生成 ──▶ SDL2 仿真 ──▶ I/O 编排设计 ──▶ 测试脚本 ──▶ 硬件移植
```

- **导入即架构化**：扫描导出树（屏幕/控件/事件），自动生成 `app_cmd` / `app_model` /
  `app_nav_table` / `app_edges` / `view_bind`；原生交互事件由 MVP 统一接管
  （页面生命周期动效保留给 View）
- **页面流转设计器**：按页面编排"哪个控件触发什么、跳到哪一页（可携带参数）、
  哪个控件显示哪个变量"——设计完自动填充 C 代码
- **仿真 + I/O 面板**：SDL2 窗口 + 虚拟外设面板（按键/旋钮/滑条/传感器），
  通过 stdin/stdout 管道协议（`CMD`/`SET`/`STATE`）驱动与观测
- **测试编排**：仿真面板上的一次点击 = 测试脚本里的一步；同一套事件契约驱动两端
- **性能统计**：FPS / 帧耗时 / LVGL 内存池与碎片率 / 构建产物体积（text/data/bss）
- **移植对称**：Presenter 是稳定边界——PC 端是虚拟外设，硬件端是驱动回调，
  两端消费同一份 I/O 契约（`projects/<工程>/io.json`）

### 快速开始（v2 桌面端）

1. 双击 `app/src-tauri/target/release/aidogui-mvp-workbench.exe`
2. 项目面板选择 `SnakeV2` → **打开**；随后可在 UI 微调、事件流、页面预览、仿真/导出、
   IO 契约、校验/测试之间切换。所有修改写回 `projects/<名>/project.json`
3. 需要重新构建桌面端时按上方 v2 说明执行 `npm run build` 与 `cargo build --release`

旧版 Qt/Tk 工作台保留为兼容入口：`AIDOGUI_MVP_Workbench.bat`（自动选择 PySide6/Tkinter），
Workbench 页 → Browse 选 AIDOGUI "Export UI Files" 目录 → **Import** → **Build** → **Run Sim**；
命令行用 `run_cli.bat --self-check`。

### 目录结构

```
desktop_app/        GUI 壳（PySide6 优先 / Tkinter 后备）+ 契约/扫描/运行器
engine/
  app/runtime/      通用 MVP 运行时（工程无关）
  host/ port/       SDL2 仿真器（交互 + 管道协议 + 脚本驱动）
  ui_import/        每工程导入树 + 生成的 mvp/（不入库，见 .gitignore）
scripts/            import_aidogui / gen_mvp / build / run_sim / fetch_lvgl ...
projects/<名>/      io.json 信号契约 + 测试脚本（入库）
toolchain/          内置 MinGW/CMake/SDL2（不入库；解压/自备，见 README_WIN.txt）
engine/vendor/      LVGL 多版本（不入库；scripts/fetch_lvgl.ps1 自动按工程切换）
```

### 工具链

- **LVGL**：`scripts/fetch_lvgl.ps1 -Mode engine`（git 浅克隆；Build 前会按工程
  要求的版本自动切换/补装）
- **MinGW / CMake / SDL2**：放入 `toolchain/`（MinGW-w64 + CMake + SDL2 devel），
  只注入子进程 PATH，不改系统环境；Linux 下用系统 gcc/cmake/SDL2 亦可

详细中文说明见 [README_WIN.txt](README_WIN.txt)。

### 架构约束

- 用户代码保护：`MVP_USER_BEGIN/END` 块重导入不丢失
- 工程隔离：每工程独立 `ui_import/<名>` + `projects/<名>`；工具零预置
- 环境隔离：内置工具链只注入子进程，不写系统 PATH
- 工程切换：改 `.active_project` 后直接 Build（颜色位深/LVGL 版本自动跟随工程）

## English

A workbench that converts **AIDOGUI Designer** LVGL exports into MVP-architected,
simulable, testable projects — and keeps the Presenter boundary stable so the
same orchestration ports to hardware.

See the Chinese section above for the full description; the architecture,
workflow and constraints are identical. Key points:

- Import scans the export tree (screens / widgets / events) and generates the
  MVP skeleton; native interaction events are taken over by the MVP layer while
  screen lifecycle effects stay with the View.
- The page-flow designer edits per-screen bindings (which control triggers what,
  which page it opens — optionally carrying navigation parameters — and which
  widget displays which model variable); C code is generated from that contract.
- The SDL2 simulator pairs with a virtual-peripheral I/O panel over a tiny
  stdin/stdout protocol (`CMD` / `SET` / `STATE`), and the same contract drives
  the scripted test runner.
- Per-project settings (color depth, required LVGL version) are detected from
  the export and applied automatically before each build.

## Status

Work in progress, developed against LVGL 9.3.x on Windows (MinGW-w64 + SDL2).
