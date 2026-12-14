# aiui MCP server

最小 stdio MCP（JSON-RPC 2.0），把 aiui CLI 与 live 控制台暴露给 Agent。工具定义由
`aiui mcp-manifest` 生成，参数以 argv 列表传递（不经过 shell）。

**当前 28 个工具：21 个 CLI 工具 + `aiui_design_request_approval` + 6 个 `aiui_live_*`
工具。没有 `aiui_design_approve`——批准只能由人类在 live 控制台里完成。**

## 配置

```json
{
  "mcpServers": {
    "aiui": {
      "command": "python3",
      "args": ["<component-root>/middleware/tooling/mcp/server.py"],
      "env": {
        "AIUI_PROJECT": "<your-project>",
        "AIUI_LIVE_URL": "http://127.0.0.1:8787"
      }
    }
  }
}
```

- `AIUI_PROJECT` 是默认项目；工具参数里的 `project` 优先。
- `AIUI_LIVE_URL` 是 live 控制台默认地址（默认 `http://127.0.0.1:8787`）；工具参数
  `url` 优先。`aiui_live_*` 工具只**代理**到已运行的 `aiui live` 会话，MCP server 自己
  不启动会话。
- 需要 Python 3.10+；legacy HTML 设计阶段才需要无头 Chrome/Edge；live 路径不需要浏览器。
- 服务器只读/写该项目内的文件；不启动网络服务（live 工具访问的是本机 loopback 端口）。
- `aiui_design_request_approval` 直接由 server 处理：探测 `GET /api/status`，返回
  `console_url`、`running`、`session`；会话没起时附带 `how_to_start: "aiui live --project <dir>"`。
  **它不写任何状态、不批准**；agent 必须请人类打开 `console_url`、在控制台输入自己的
  批准语并点击 Approve，然后才能 `aiui gen`。

## 工具（28 个）

### 设计 / 导入 / 生成

| 工具 | 作用 |
|---|---|
| `aiui_status` / `aiui_doctor` | 阶段、门禁、环境 |
| `aiui_design_ingest` | 收编图片/HTML/LVGL C/笔记 |
| `aiui_design_build` / `shot` / `preview` | legacy HTML 原型构建/截图/单屏预览 |
| `aiui_design_check` | 门禁；`render=true` 时截图 + 跑 scenario（legacy 路径） |
| `aiui_design_request_approval` | **只返回控制台 URL**（`console_url`）；不批准、不写状态 |
| `aiui_design_reopen` | 撤销批准（改设计后） |
| `aiui_import_lvgl_c` / `ref` / `figma` | IDE C / 参考素材 / Figma 导入 |
| `aiui_gen` / `aiui_lint` | 投影生成 / 漂移与审计检查 |
| `aiui_gen_plan` | 增量生成计划（不写盘） |
| `aiui_acceptance_package` / `status` | 人类验收包 / 读取决定（legacy 生成 C 路径） |
| `aiui_build` / `aiui_test` | 编译生成工程 / 跑 C 测试 |
| `aiui_verify` | 构建 + 测试 + 热力图/结构 F1/性能/泄漏门禁 |
| `aiui_perf` / `aiui_size` | 堆与帧耗时 / section 体积 |

### live 控制台（6 个，代理到 `aiui live`）

| 工具 | 对应端点 | 作用 |
|---|---|---|
| `aiui_live_status` | `GET /api/status` | 会话、哈希、reload、sim 状态 |
| `aiui_live_send` | `POST /api/send` | `cmd`/`event`/`tap`/`set`/`state`/`screen`；`value` 默认 0 |
| `aiui_live_shot` | `POST /api/screenshot` | 真实帧写到 `design/shots/`，返回 file/sha256/宽高 |
| `aiui_live_scenario` | `POST /api/scenario/{run,record}` | 按 `name` 跑场景、`steps` 内联步骤、`record=start/stop`+`save` 录制 |
| `aiui_live_inspect` | `POST /api/inspect` | 按 `(x, y)` 命中控件，返回 id/type/rect/props/style/source/markup |
| `aiui_live_apply` | `POST /api/spec/apply` | 结构化编辑（`ops`）并热重载；失败原子回滚 |

**批准不在 MCP 里**：没有 approve 工具，`POST /api/approve` 只接受控制台里人类输入
的短语；`design approve --receipt` 也不经 MCP 暴露。详见
[`LIVE-API.md`](../../docs/LIVE-API.md) §5–§6。

## 冒烟

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"aiui_status","arguments":{"project":"test_examples/demo-2s"}}}' \
 | python3 middleware/tooling/mcp/server.py
```

`tools/call` 的 `content[0].text` 原样返回 CLI 的 `--json` 输出；退出码非 0 时
`isError=true`。live 工具需要先启动 `aiui live --project <dir> --sim real`（或
`--sim stub`），例如：

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"aiui_live_status","arguments":{}}}' \
 '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"aiui_design_request_approval","arguments":{}}}' \
 | python3 middleware/tooling/mcp/server.py
```

测试见 `middleware/tests/python/test_mcp.py` 与 `test_cli_live.py`（工具数 = 28、无
approve、6 个 live 工具、`request_approval` 只返回 URL）。
