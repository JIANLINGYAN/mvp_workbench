# Web IO 面板

`aiui panel --project <dir>` 启动一个本地 Web 面板：一个仿真器进程、静态单页 UI、
REST API。它是**开发调试工具**，不是人类验收交付物；人类验收用
`aiui acceptance package` 生成的原生 `review` 程序 + `report.html`。

```bash
aiui build --project <dir>
aiui panel --project <dir>          # 自动打开浏览器，随机端口
aiui panel --project <dir> --port 8080 --no-open
```

## 功能

- 屏幕切换、命令/事件按钮（含 int 参数）、subject 滑块/开关/文本；
- 设备实时帧（`/api/frame.png`）；点击画面命中控件 → TAP；
- 控件下拉 + TAP/SET；
- Widgets 树 / State / Perf / 协议日志；
- 录制：记录 cmd/event/tap/set/state；导出 scenario JSON；一键回放；
- 参考图对比：逐像素报告 + 热力图 overlay；
- 只绑定 `127.0.0.1`；不修改工程文件。

## REST

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/panel` | panel.json + 项目信息 |
| GET | `/api/state` `/api/tree` `/api/perf` `/api/log` | 仿真状态 |
| GET | `/api/frame.png` | 当前帧 SNAP |
| GET | `/reference/<png>` | 批准参考图 |
| POST | `/api/send` | `{kind,name,value}` |
| POST | `/api/replay` | `{steps:[...]}` |
| POST | `/api/diff` | `{reference}` → 像素报告 + `/api/heatmap.png` |

## 无 UI 客户端

```python
from middleware.tooling.devpanel.client import SimClient
with SimClient("build/sim_sdl", ".") as sim:
    sim.cmd("TEMP_UP")
    print(sim.state())
    sim.snap("out.png")
```

`aiui verify` 用的就是这个客户端。面板依赖已构建的 `build/sim_sdl`；先 `aiui build`。
