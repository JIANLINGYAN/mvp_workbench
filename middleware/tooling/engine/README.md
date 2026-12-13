# middleware/tooling/engine — SDL/LVGL 仿真宿主

生成的工程通过 `middleware/tooling/engine/aiui_sim.cmake` 复用这里的宿主：SDL 窗口/输入、PNG 截图、
管道协议。引擎本身不知道页面/业务/控件名，这些由生成的 `sim/sim_app.c` 提供。

## 构建

```bash
aiui build --project <dir>          # 生成工程：CMake + sim_sdl + 测试
aiui sim   --project <dir>          # 有窗口
aiui sim   --project <dir> --headless
```

`aiui build` 自动发现 `tools/bin/{cmake,gcc}`（便携）或系统工具；LVGL 9.5 来自
`.aiui/vendor/lvgl/9.5.0` 或组件 `tools/opt/lvgl-9.5.0`。

## 管道协议（`--pipe`，逐行）

| 请求 | 响应 | 说明 |
|---|---|---|
| `CMD <name> [arg]` / `EVENT <name> [arg]` | `OK CMD` / `OK EVENT` | 发给 M |
| `TAP <widget>` | `OK TAP` | 模拟点击（开关会切换） |
| `SET <widget> <int>` | `OK SET` | 模拟拖动/设值 |
| `STATE?` | `STATE {json}` | 所有 subject 当前值（host cache） |
| `STATE <subj>=<value>` | `OK STATE` | V-only 注入，绕过 M |
| `WIDGETS?` | `WIDGETS a,b,c` | 当前屏控件名 |
| `SNAP <path.png>` | `SNAP <path>` | LVGL 软快照 |
| `SCREEN?` / `SCREEN <id\|idx>` | `SCREEN <idx>` / `OK SCREEN` | 查询/强制切屏（测试） |
| `TICK <ms>` | `OK TICK` | 推进固定时间（确定性截图） |
| `TREE?` | `TREE {json}` | 控件树（类型/名字/坐标/文本/值） |
| `PERF?` | `PERF {json}` | heap、帧耗时 p50/p95/max、计数 |
| `QUIT` | `OK QUIT` | 退出 |

未知名字返回 `ERR ...`。面板/verify 用 `middleware/tooling/devpanel/client.py`。

## 一个生成工程提供什么

`sim/sim_app.c` 实现 `middleware/tooling/engine/host/sim_app.h` 的 `sim_app_t`：
窗口尺寸、按键到命令映射、`init/tick`、cmd/event/tap/set/state/widgets，
以及可选的 `tree/perf/screen/set_screen/set_state`。`aiui gen` 自动生成。

## 注意

- `--headless` 设置 `SDL_VIDEODRIVER=dummy`，CI/verify 不需要显示器。
- `SNAP` 使用 `lv_snapshot_take`，与 LVGL 实际渲染像素一致。
- `PERF?` 的帧耗时只统计 `APP->tick()`（pump + render + flush），不是目标板 CPU 时间。
