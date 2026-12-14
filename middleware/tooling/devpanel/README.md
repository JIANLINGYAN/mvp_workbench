# Web IO 面板

`aiui panel --project <dir>` 启动一个本地 Web 面板：一个仿真器进程、静态单页 UI、
REST API。它是**开发调试工具**，不是人类验收交付物；人类验收用
`aiui acceptance package` 生成的原生 `review` 程序 + `report.html`（legacy 生成 C 路径）。

> **live 路径**：默认人类界面是 `aiui live` 的 LIVE-API v1 控制台（`/`；同一套共享静态
> 资源也由 `aiui live` 在 `/console` 提供，见 `middleware/docs/LIVE-API.md` §1/§3）。
> 批准/回执只在 `aiui live` 控制台完成；`aiui panel` 不参与回执批准，仅保留为
> legacy/开发调试入口。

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

## LIVE-API v1（实时控制台）

`middleware/generator/aiui/live_api.py` 实现 `middleware/docs/LIVE-API.md` 的
端点（status/frame.png/state/tree/log/perf/coverage + send/replay/scenario/
screenshot/inspect/spec/apply/reload/approve/close）。它是**新增**能力，
`aiui panel` 的行为保持不变。

```bash
# 独立启动（需要工程里有 design/app.ui.xml；没有构建产物时用 --sim stub）
python3 -m middleware.generator.aiui.live_api --project <dir> --sim stub
# live: http://127.0.0.1:<random-port>/   ← 浏览器控制台（人类批准短语入口）
```

- 默认只绑定 loopback；`--host 0.0.0.0` 必须再加 `--allow-remote`。
- `--sim auto` 优先用 `build/sim_sdl`（复用上面的 `SimClient`），没有则退回
  进程内 stub（执行 UI-MARKUP rules，用于 sim 未就绪时联调/测试）。
- `--allow-remote`/`--markup`/`--open`/`--receipt-timeout` 见 `--help`。
- `--trace design/traces/x.json`（可重复）把已录制的 trace 计入覆盖率，配
  合 `GET /api/coverage` 的 items/waivers。
- 帧仍是单帧 PNG（`GET /api/frame.png`，控制台轮询）；P1 故意没做 MJPEG
  流，避免阻塞里程碑，后续可加向后兼容的 stream 端点。
- 批准端点只接受非空人类短语（控制台输入），写
  `design/approved/receipt.json`；回执校验/写入通过
  `LiveSession(receipt_backend=...)` 可替换为 I 的 receipt 模块。
- 给 G 的接线钩子：`from middleware.tooling.devpanel.server import serve_live`
  （`aiui live` 命令一行可接）。
- 测试：`python3 -m unittest middleware.tests.python.test_live_api -v`。

