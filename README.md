# AIUI Middleware Workbench

一个**不依赖设计器**的嵌入式 UI 工作台：中间件 SDK + 示例 + SDL 仿真 + 像素对比。

```
M（纯 C）  ── subject 最新值 ──▶  aiui bus  ──▶  V（LVGL）
          ◀── cmd / event ─────
```

- 中间件核心**零 OS、零 libc、零 LVGL 依赖**，只有 5 个端口函数。
- 契约是「状态 + 命令/事件」，**不含 widget id**：页面可以整体重写而不动业务。
- 同一份 JSONL 剧本，M 侧和 V 侧各跑一遍，可独立回归。
- SDL 仿真、像素热力图、HTML 参考图渲染都保留，并封装成了 MCP 工具。

> EEZ Studio / `.eez-project` / 旧 MVP 生成链已全部移除（见文末）。

---

## 1. 目录

```
middleware/            aiui SDK：总线、契约生成、协议、端口层、LVGL 适配
  include/aiui/*.h     公开头文件
  src/*.c              核心（无 libc）+ port_host / port_bare + scenario_stdio + lvgl_view
  tools/gen_contract.py
  PORTING.md           FreeRTOS / Zephyr / 裸机移植指南
examples/KnobDash/     示例：3 屏 160×120，M 与 V 完全分开
engine/                SDL 仿真器（LVGL + SDL2 + CMake）
  host/sim_main.c      通用 SDL 宿主：方向键=编码器，S=截图
  host/png_write.c     无 zlib 的 RGBA PNG 写入
  port/sdl/            LVGL SDL 显示/输入移植层
  vendor/lvgl/         LVGL 9.3（不入库，fetch_lvgl 拉取）
core/                  Python：像素对比 + HTML 参考图渲染（仅标准库）
mcp/server.js          最小 stdio MCP：出帧 / 对比 / 渲染 / 列帧 / 自检
tests/vision_selftest.py
scripts/               构建与环境检测
docs/research/         架构调研报告
```

## 2. 快速开始

```bash
# 1) 中间件自检（协议字节布局 + 总线语义）
make -C middleware test
make -C middleware freestanding     # 证明核心没有 libc/OS 依赖

# 2) 示例：复制中间件到自己的 build 树 -> 编译安装 -> 测试 -> 出 6 张图
cd examples/KnobDash && ./run.sh

# 3) SDL 仿真窗口（需要 SDL2；Windows 用 scripts/build.ps1）
./scripts/build.sh
./engine/build/sim_sdl
```

仿真窗口按键：`←/↑` = UP，`→/↓` = DOWN，`Enter/Space` = PUSH，`Backspace` = BACK，
`S` = 截图到 `build/sim_shot.png`，`Esc/Q` = 退出。

## 3. 测试矩阵

|  | 假 V | 真 V（LVGL） |
|---|---|---|
| **真 M** | `spike_m` / `make test` | SDL 仿真 + 截图 |
| **录制流** | 契约断言 | `knobdash_sim test-v` 回放 |

同一份 `examples/KnobDash/scenario/knobdash.jsonl` 驱动两端：

```bash
cd examples/KnobDash
./build/knobdash_sim test-m   # 只跑业务，不链接 LVGL 也能编
./build/knobdash_sim test-v   # 只跑 LVGL，喂录制状态流
```

## 4. 像素对比 / MCP

```bash
python -m core.cli compare a.png b.png --preview diff.png --out report.json
python -m core.cli render --html ref.html --out ref.png --width 160 --height 120
python -m core.cli selftest
```

MCP（stdio JSON-RPC，无第三方依赖）：

```json
{
  "mcpServers": {
    "aiui": { "command": "node", "args": ["<root>/mcp/server.js"] }
  }
}
```

工具：`render_frames` / `compare_images` / `render_html` / `list_frames` / `vision_selftest`。
详见 `mcp/README.md`。

## 5. 约定

1. **契约里没有 widget id**：`contract.json` 只描述 subject / command / event。
2. **V 可以本地反应，但不能本地做业务决定。**
3. 瞬时 UI 状态（hover/pressed/scroll/动画）不进契约。
4. 中间件核心不 include `<stdio.h>` / `<stdlib.h>` / `<string.h>`；需要外部世界就加一个 `aiui_port_*`。
5. 页面（`examples/*/src/ui_*.c`）由页面作者/AI 拥有；业务（`app_rules.c`）由应用作者拥有。

## 6. 已移除（EEZ 时代）

- `eez-studio/`、`EEZ-Studio-MVP/`、`START-EEZ-MVP.bat`
- `.eez-project` 设计文件与 `projects/` 示例（KnobDash / TymphanyPA）
- EEZ → IR → C 生成链：`core/{ir,adapters,templates,generator,ui_tree_generator,layout,packager,...}`
- 旧 MVP 运行时：`engine/app/runtime/*`、`engine/ui_import/*`
- 旧的 58 工具 MCP（绑定 `.eez-project`）：`MCP-GUIDE.md`、`MCP-TOOLS.md`
- 旧管道仿真器 `main_sdl.c` / `main_script.c` 与 Tymphany 相关脚本

保留并重写的是：SDL 编译链、PNG 软快照、像素对比/热力图、HTML 参考图、以及一个**不依赖设计器**的 MCP。
