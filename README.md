# AIUI Middleware Workbench

三个目录，一条边界：

```
middleware/   ① 中间件框架 —— 核心产物，可交付的基础组件
examples/     ② 测试用例子 —— 只用来验证框架，复制框架过去用，不进 git
tools/        ③ 编译与工具链 —— SDL 仿真、像素对比、MCP、脚本、编译器
```

```
M（纯 C）  ── subject 最新值 ──▶  aiui bus  ──▶  V（LVGL）
          ◀── cmd / event ─────
```

- 框架核心**零 OS、零 libc、零 LVGL 依赖**，只有 5 个端口函数。
- 契约是「状态 + 命令/事件」，**不含 widget id**：页面可整体重写而不动业务。
- 例子**复制**框架到自己的 `build/` 里编译安装，从不改框架源码。

---

## ① middleware/ —— 框架

```
middleware/
  include/aiui/      config port version types schema bus protocol scenario backend lvgl_view
  src/               bus schema scenario protocol | port_host port_bare | scenario_stdio | lvgl_view
  tools/gen_contract.py
  tests/             协议字节布局、总线语义
  docs/              架构调研
  CMakeLists.txt  Makefile  README.md  PORTING.md
```

```bash
make -C middleware test
make -C middleware freestanding     # 证明核心没有 libc/OS 依赖
```

## ② examples/ —— 例子（不进 git）

每个例子是一个独立目录，`run.sh` 会：

1. 把 `middleware/` **复制**到 `build/sdk/src/`
2. 在副本里编译并安装到 `build/sdk/install/`
3. 只 include 安装产物、只链接 `libaiui*.a`

```bash
cd examples/KnobDash
./run.sh
```

`examples/` 整个目录被 `.gitignore` 排除。想新建例子时，复制一个现有例子即可；
框架的修改永远回到 `middleware/`，不在这里改。

## ③ tools/ —— 工具链

```
tools/
  engine/      SDL 仿真器（LVGL + SDL2 + CMake），通用 sim_main.c
  vision/      PNG 对比 / 热力图 / HTML 参考图（纯标准库）
  mcp/         最小 stdio MCP：出帧 / 对比 / 渲染 / 列帧 / 自检
  scripts/     build.sh|ps1、detect_env、fetch_lvgl、apply_lvgl_patches
  toolchain/   便携编译器（不入库）
```

```bash
./tools/scripts/build.sh          # 构建 tools/engine/build/sim_sdl
./tools/engine/build/sim_sdl      # 需要 examples/ 里至少有一个例子

python -m tools.vision.cli compare a.png b.png --preview diff.png
python -m tools.vision.cli selftest
```

MCP（stdio JSON-RPC，无第三方依赖）：

```json
{
  "mcpServers": {
    "aiui": { "command": "node", "args": ["<root>/tools/mcp/server.js"] }
  }
}
```

工具：`render_frames` / `compare_images` / `render_html` / `list_frames` / `vision_selftest`。

## 约定

1. **框架是产品**：`middleware/` 的任何改动都要能通过 `make -C middleware test` 和 `freestanding`。
2. **例子不是产品**：例子只消费框架，不能要求框架为某个例子加特例。
3. **契约里没有 widget id**；V 可以本地反应，但不能本地做业务决定。
4. 框架核心不 include `<stdio.h>` / `<stdlib.h>` / `<string.h>`。
5. 三个目录之外不放代码；根目录只保留 `README.md` / `ARCHITECTURE.md` / `.gitignore`。

规范细节见 `ARCHITECTURE.md`，SDK 用法见 `middleware/README.md`，移植见 `middleware/PORTING.md`。
