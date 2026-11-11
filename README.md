# AIDOGUI MVP Workbench · NADIR-9 MINI

把 **EEZ Studio 设计的 UI** 变成 **可编译、可仿真、可被 AI 驱动** 的纯 C MVP 工程。
本包只带一个示例工程：`nadir9_mini`（160×128，9 页菜单）。LVGL、EEZ Studio 便携版、
MCP server 及其依赖随包；**工具链（MinGW / CMake / SDL2）不随包**，需从构建机把整个
`toolchain/` 目录拷入解压目录后再编译 / 仿真（见下方「重建」）。

```
nadir9_mini.eez-project (EEZ 设计) ──导出──▶ project.json (中立 IR，唯一真源)
                                              │
                                              ├─▶ mvp/{domain,model,presenter,view}/  纯 C 骨架
                                              ├─▶ ui/                                LVGL 页面树
                                              └─▶ sim_sdl.exe                         SDL2 仿真
                                                       ▲
                        IDE 里的 AI ── MCP (stdio JSON-RPC) ── 46 个工具
```

> 架构规范见 [ARCHITECTURE.md](ARCHITECTURE.md)，AI 接入指南见 [MCP-GUIDE.md](MCP-GUIDE.md)，
> 工具清单见 [MCP-TOOLS.md](MCP-TOOLS.md)。

---

## 1. 环境

| 依赖 | 要求 | 说明 |
|---|---|---|
| Windows | 10 / 11 x64 | 便携版 Electron 与 MinGW 工具链均为 Windows 版 |
| Python | **3.10+**，命令 `python` 在 PATH | `core/` 只用标准库，不需要 pip 安装 |
| Node.js | **18+** | 只用于跑 MCP server；EEZ Studio 自带 Electron，无需单独 Node 也能开界面 |

`engine/vendor/lvgl/`（9.3.0，含已应用的算术补丁）随包提供，不需要联网下载。
`toolchain/`（CMake 3.31.6 / MinGW-w64 GCC 14.2.0 / SDL2 2.30.9）**不随包**：从构建机把
整个 `toolchain/` 复制到解压目录即可（预编译的 `sim_sdl.exe` 运行也需要其中的 MinGW 运行期 DLL）。
若 `python` 不在 PATH，可设环境变量 `MVP_PYTHON=<python.exe 绝对路径>`。

## 2. 三个入口

| 双击 | 作用 |
|---|---|
| **`START-EEZ-MVP.bat`** | 启动改造版 EEZ Studio，并**直接打开 nadir9 的设计文件**（同时设置 `MVP_WORKBENCH_ROOT`） |
| **`RUN-NADIR9.bat`** | 依次执行 `generate → build → 启动 sim_sdl.exe`，验证整条 C 生成链 |
| IDE 的 MCP 配置 | 让 AI 通过 46 个工具从零设计 / 改 IR / 跑仿真 / 自己验证，见 §4 |

### 关于「导入不了工程」

EEZ Studio 的 **File → Open 只接受 `.eez-project` / `.eez-dashboard` 单文件**，
不能打开文件夹，也不能打开 JSON。而：

- `projects/nadir9_mini/nadir9_mini.eez-project` —— **设计文件**，用 Ctrl+O 打开它；
- `projects/nadir9_mini/project.json` —— **中立 IR（唯一真源）**，是 C 代码/仿真/MCP 的输入，**不是设计文件，无法被设计器打开**。

数据流是单向的 `EEZ 设计 → IR`：在 EEZ Studio 里改完设计，点工具栏
**`</> 导出 MVP 纯 C 骨架`**（或 MCP 的 `export_mvp`）重新生成 IR 与 C。
没有「把 project.json 反灌回设计器」的通道。本包已把设计文件放在工程目录里，
`START-EEZ-MVP.bat` 会带它启动，所以正常不需要手动找文件。

## 3. 目录结构

```
<解压目录>/
  START-EEZ-MVP.bat          启动 EEZ Studio + 打开 nadir9 设计
  RUN-NADIR9.bat             一键生成 / 构建 / 仿真
  README.md  ARCHITECTURE.md  MCP-GUIDE.md  MCP-TOOLS.md
  core/                      Python 内核（headless，零第三方依赖）
    ir/                      中立 IR 模型 + schema.json + 控件注册表
    templates/               纯文本 C 模板（*.tpl）
    generator.py             IR → 分层 C 骨架（唯一渲染器）
    ui_tree_generator.py     IR → LVGL 页面树
    io_generator.py          IR → IO 表 / KV store / 绑定
    layout.py                生成物布局唯一映射（文件 ↔ 层目录）
    arch_check.py            严格单向依赖静态检查
    project.py / cli.py      工程管理与统一 JSON CLI
  engine/                    C 运行时 + SDL2 宿主 + CMake
    app/runtime/             app_types / app_presenter / app_nav / app_view / app_bridge
    host/ port/sdl/          管道协议（CMD/SET/STATE?/TAP/QUIT）与 SDL2 移植层
    vendor/lvgl/             LVGL 9.3.0 源码（随包）
    ui_import/.active_project  当前工程 = nadir9_mini
    build/                    sim_sdl.exe / sim_script.exe / SDL2.dll（预编译）
  toolchain/                 MinGW / CMake / SDL2（**不随包**：从构建机拷入解压目录）
  projects/nadir9_mini/      **唯一工程，自包含**
    nadir9_mini.eez-project  EEZ 设计文件（可重新打开修改）
    project.json             IR 唯一真源
    io.json                  兼容视图（由 IR 导出）
    ui/                      LVGL C 页面树（含 images/、fonts/）
    mvp/                     生成骨架，按层分目录
      domain/ model/ presenter/ view/
      ARCHITECTURE.txt / mvp_meta.json / transitions.csv
    user/                    用户自己的代码（唯一落点，生成器永不覆盖）
  eez-studio/                改造版 EEZ Studio 源码 + 编译产物（独立 GPL-3.0 仓库）
    build/mvp-bridge/mcp-server.js   MCP server（预编译）
    node_modules/                    MCP 运行时依赖（随包）
  EEZ-Studio-MVP/           便携版 Electron 应用（EEZ Studio.exe）
  scripts/                   构建链 + package.ps1（重新打包脚本）
```

## 4. MCP：让 AI 驱动整套流程

**它是 stdio JSON-RPC，不是 HTTP 服务**：没有端口、没有 URL、界面里不用填地址。
在 IDE 的 MCP 配置里用 `command + args` 拉起进程即可：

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

**界面内也能看到说明**（不需要翻文档）：

- 工具栏 `?`（`MCP 使用说明`）→ 弹出完整指南；
- 菜单 **Help → MCP 使用说明** → 打开设置页的「MCP Server」分区；
- 菜单 **View → Settings → MCP Server (stdio)** → 同一份说明，含按当前解包目录自动填好的配置片段、工具分组、从零建 UI 的调用顺序和排错清单。

共 **46 个工具 / 6 组**：读设计 13、改设计文件 13、改 IR 架构 7、导出与仿真 6、验证 2、IO 驱动 5。
AI 可以用 `create_project / create_page / create_widget / set_widget_style` 从零建页面，
用 `export_mvp` 生成 C，用 `sim_start / sim_send` 驱动仿真，最后用
`assert_state / capture_screenshot` **自己验证**结果。完整流程和能力边界见
[MCP-GUIDE.md](MCP-GUIDE.md)。

## 5. 常用命令

在包根目录打开命令行：

```powershell
python -m core.cli list                  # 列出工程 + active
python -m core.cli ir       nadir9_mini  # 打印 IR
python -m core.cli validate nadir9_mini  # Schema 校验
python -m core.cli generate nadir9_mini  # IR → C 骨架（自动补 UI 树）
python -m core.cli check    nadir9_mini  # 依赖方向检查
python -m core.cli layout   nadir9_mini  # 打印生成物架构图
python -m core.cli build    nadir9_mini  # CMake → engine/build/sim_sdl.exe
python -m core.cli export   nadir9_mini  # 导出自包含 LVGL 组件包
powershell -File scripts/package.ps1      # 重新打一个可分发的完整 ZIP
```

仿真管道（需 `AIDOGUI_SIM_PIPE=1`，MCP 会自动设置）：
`CMD <命令名>` / `SET <字段> <值>` / `STATE?` / `TAP` / `QUIT`。
菜单的通用行为（UP / DOWN / PUSH / BACK）由生成器产出 `mvp/model/menu_behaviour.c`，
按键命令可在 IR 的 `screen.menu.*_command` 里改；工程特有逻辑只写在 `user/`。

## 6. 设计还原与已知限制

- **样式 / 字体所见即所得**：EEZ 的全局 + 本地样式合并进 IR，页面树里生成
  `lv_obj_set_style_*`；内置字体 `MONTSERRAT_n` 直接映射到 LVGL 内置字体，
  构建脚本按 IR 自动在 `lv_conf.h` 打开对应字号。
- **图片走 C 数组**：复用 EEZ 自带 `lv_img_conv_v9`，IR 只存 `assets[]` 引用。
- **EEZ Flow 用于事件流编排**（页面级 `userPages[].components + connectionLines`
  优先，动作级 `data.actions[]` 补充），但生成物是我们自己的 MVP 纯 C 骨架，
  不含 EEZ 的 C++ flow 运行时。
- **自定义 TTF 字体转换器未实现**：IR 管道已通（`fonts[].kind = "file"`），
  但 `ofs_y` 基准需逐字体验证；请先用 EEZ 内置字体。
- `userWidgets[]`（自定义组件）目前不进 IR。
- `Titillium Web 14` 比 `Montserrat 14` 窄约 18%，nadir9 行文字用 `MONTSERRAT_12`，
  `›` 用 ASCII `>` 代替。

## 7. 架构红线

1. `projects/nadir9_mini/project.json` 是**唯一真源**；`mvp/` 与 `ui/` 全部由 IR 生成，
   不要手写 C 硬做界面。
2. 用户代码唯一落点是 `projects/nadir9_mini/user/`，生成器永不覆盖。
3. 严格单向依赖 `port → view → nav → presenter → model → domain`；
   只有 `view/` 与 nav/port 可碰 LVGL，`core.cli check` 静态强制。
4. EEZ Studio 只做设计输入；IR 与生成物是中立格式，不是 EEZ 导出格式。
