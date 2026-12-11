# 上位机面板

Tkinter 写的控制面板：启动 `sim_sdl --pipe`，按钮发命令/事件，点控件、设值、读状态、截图预览。

```bash
# 1) 构建某个 example 的仿真器
SIM_EXAMPLE=AA_device ./tools/scripts/build.sh

# 2) 打开面板
python tools/panel/panel.py --example AA_device
```

- 左边：contract 里的命令/事件按钮、TAP/SET 输入框、STATE?/SNAP、subject 列表
- 右边：协议日志 + 截图预览（SNAP 自动加载 PNG）

无显示环境自检：

```bash
python tools/panel/panel.py --check --example AA_device
```

参数：`--sim <exe>`、`--contract <json>`、`--example <name>`。
