# aiui MCP server

最小 stdio MCP（JSON-RPC 2.0），把 aiui CLI 暴露给 Agent。工具定义由
`aiui mcp-manifest` 生成，参数以 argv 列表传递（不经过 shell）。

## 配置

```json
{
  "mcpServers": {
    "aiui": {
      "command": "python3",
      "args": ["<component-root>/middleware/tooling/mcp/server.py"],
      "env": { "AIUI_PROJECT": "<your-project>" }
    }
  }
}
```

- `AIUI_PROJECT` 是默认项目；工具参数里的 `project` 优先。
- 需要 Python 3.10+；设计阶段需要无头 Chrome/Edge。
- 服务器只读/写该项目内的文件；没有网络服务。

## 工具（22 个）

| 工具 | 作用 |
|---|---|
| `aiui_status` / `aiui_doctor` | 阶段、门禁、环境 |
| `aiui_design_ingest` | 收编图片/HTML/LVGL C/笔记 |
| `aiui_design_build` / `shot` / `preview` | 构建/截图/单屏预览 |
| `aiui_design_check` | 门禁；`render=true` 时截图 + 跑 scenario |
| `aiui_design_approve` | 冻结批准；**必须** `user_confirmed=true` + 用户原话 |
| `aiui_design_reopen` | 撤销批准 |
| `aiui_import_lvgl_c` / `ref` / `figma` | IDE C / 参考素材 / Figma 导入 |
| `aiui_gen` / `aiui_lint` | 投影生成 / 漂移检查 |
| `aiui_gen_plan` | 增量生成计划（不写盘） |
| `aiui_acceptance_package` / `status` | 人类验收包 / 读取决定 |
| `aiui_build` / `aiui_test` | 编译生成工程 / 跑 C 测试 |
| `aiui_verify` | 构建 + 测试 + 热力图/结构 F1/性能/泄漏门禁 |
| `aiui_perf` / `aiui_size` | 堆与帧耗时 / section 体积 |

## 冒烟

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"aiui_status","arguments":{"project":"test_examples/demo-2s"}}}' \
 | python3 middleware/tooling/mcp/server.py
```

`tools/call` 的 `content[0].text` 原样返回 CLI 的 `--json` 输出；退出码非 0 时
`isError=true`。批准工具在 `user_confirmed` 不为 true 时直接拒绝，不会调用 CLI。
