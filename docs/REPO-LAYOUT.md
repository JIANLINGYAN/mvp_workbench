# 仓库布局与工具边界

## AI/开发工具（`aiui`）

- `generator/aiui/`：设计、投影、生成、验证、导入、验收打包。
- `tools/engine/`：SDL/LVGL 宿主、端口、原生 review 程序。
- `tools/vision/`：PNG 比较/热力图。
- `tools/devpanel/`：**开发调试用** Web IO 面板（不是人类验收交付物）。
- `tools/mcp/`：MCP stdio server。
- `tools/scripts/`：`bootstrap.sh`（便携工具链）、`verify.sh`（一键验证）。
- `skills/`：Agent 工作流。

## 人类验收（验收包）

- `acceptance/<project>/`：由 `aiui acceptance package` 生成，**不入库**。
- `review`：单窗口原生程序（设备 + 按交互生成的 IO 面板）。
- `report.html`：人类报告。
- `acceptance.json`：人类 Accept/Reject。

## 运行时/生成物

- `middleware/`：C SDK（M/V/P、bus、scenario、lvgl_view）。
- 生成项目：`contract/`、`ui/`、`app/`、`sim/`、`tests/`、`panel/`、`reference/`。
- `fixtures/demo-2s/`：验收 fixture（已批准/生成/验证）。

## 已删除的旧东西

- `tools/panel/panel.py`（旧 Tkinter 面板）。
- `tools/scripts/build.sh`（被 `aiui build` 取代）。
- `middleware/zh/`（中文镜像，已退役）。
- `tools/mcp/server.js`（被 Python stdio server 取代）。

## 约定

- 生成文件带 `@generated` banner；不要手改，用 `--adopt`/`--force`/`--new`。
- 人类验收只依赖 `run.sh` + `report.html`；开发面板不参与验收。
- `html/` 是用户外部素材，不属于固定格式原型，不纳入本仓库流程。
