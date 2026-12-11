# aiui MCP server

最小 stdio MCP 服务，只保留 EEZ 移除后仍然通用的能力：**出帧、像素对比、HTML 参考图、列帧、视觉自检**。
没有设计文件知识，也没有项目专属工具。

## 配置

```json
{
  "mcpServers": {
    "aiui": {
      "command": "node",
      "args": ["<workbench-root>/tools/mcp/server.js"]
    }
  }
}
```

可选环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `AIUI_PYTHON` | `python3`（Windows 为 `python`） | 跑 `tools.vision.cli` 的解释器 |
| `AIUI_ROOT` | `server.js` 的上两级目录 | 工作台根目录 |

## 工具

| 工具 | 作用 |
|---|---|
| `render_frames` | 跑 `examples/KnobDash` 的 demo，产出 6 张 160×120 PNG（LVGL 软快照） |
| `compare_images` | 逐像素对比，返回 `pass / changed_pixels / diff_ratio / regions / hint` |
| `render_html` | 无头 Edge/Chrome 按精确视口渲染 HTML 参考图 |
| `list_frames` | 列目录里的 PNG（大小、时间） |
| `vision_selftest` | 跑 `tools.vision.cli selftest` |

## 手动冒烟

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 | node mcp/server.js
```
