# tools/engine — 通用 SDL 仿真器

一个 `sim_sdl` 可以仿真任意 example：页面和业务通过 `host/sim_app.h` 接进来，
宿主只负责 SDL 窗口、按键、管道协议和截图。

## 构建

```bash
SIM_EXAMPLE=AA_device ./tools/scripts/build.sh
SIM_EXAMPLE=KnobDash  ./tools/scripts/build.sh
```

产物：`tools/engine/build/sim_sdl`（example: `<SIM_EXAMPLE>`）。

## 交互

| 按键 | 作用 |
|---|---|
| ←/↑ | `cmd_up` |
| →/↓ | `cmd_down` |
| Enter/Space | `cmd_push` |
| Backspace | `cmd_back` |
| S | 截图到 `build/sim_shot.png` |
| Esc/Q | 退出 |

按键映射来自 `examples/<名>/src/sim_app.c` 的 `sim_app_t`。

## 管道协议（上位机面板用）

启动加 `--pipe`，每行一条命令：

```
CMD <name> [arg]      发命令给 M
EVENT <name> [arg]    发事件给 M
TAP <widget>          模拟点击控件
SET <widget> <int>    模拟拖动/设值
STATE?                打印 STATE k=v k=v
SNAP <path.png>       截当前屏（SNAP <path> 回应）
QUIT
```

未知名字返回 `ERR ...`，成功返回 `OK ...`。面板见 `tools/panel/`。

## 一个 example 要提供什么

`examples/<名>/src/sim_app.c` 实现 `sim_app_t`：

```c
const sim_app_t *sim_app(void);
```

其中 `init(disp)` 里做 `aiui_bus_init` + 业务 init + 页面创建（用传入的 disp），
`tick()` 里做 `app_tick()` + 页面 pump。其余钩子用于管道控制和 `STATE?`。
