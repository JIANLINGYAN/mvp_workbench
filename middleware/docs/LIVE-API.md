# AIUI LIVE-API v1 — 实时设备/控制台契约

> 状态：P0 契约（LVGL **9.5.0**，UI-BIN v1）。
> 实现方：`middleware/generator/aiui/live.py` + `middleware/tooling/devpanel/`。
> 消费方：人类控制台、CLI、MCP、agent 集群。

## 1. 进程模型

`aiui live --project <dir>` 启动一个长驻会话：

```
host compiler (Python)           sim (C, SDL/LVGL)              console (HTTP)
design/*.ui.xml ──parse/compile──▶ ui.bin ──load/reload──▶ 真实控件树
        ▲                                   │
        └──── spec/apply (patch) ───────────┴── state/tree/log/perf/frame
                                             └── send(cmd/event/tap/set)/replay
```

- 默认只绑定 `127.0.0.1`；`--host` 可显式放开（默认拒绝）。
- 端口 `0` = 随机端口；启动后打印 `live: http://127.0.0.1:<port>/`。
- 会话把预览构建放在 `.aiui/live/`，**不写正式投影**；正式 `gen` 仍由回执门禁。
- 一个进程一个 active db/view（与 `lvgl_view` 相同限制）。

## 2. 通用约定

- 请求/响应 `application/json; charset=utf-8`；截图/帧为 `image/png`。
- 成功：`{"ok":true, ...}`；失败：`{"ok":false,"error":{"code","message","hint","details?}}`。
- 所有时间 ISO-8601（本地时区），所有哈希为小写 hex sha256。
- 错误码：

| code | 说明 |
|---|---|
| `LIVE_NO_SESSION` | 未启动/已关闭 |
| `LIVE_BAD_REQUEST` | 参数/JSON 非法 |
| `LIVE_COMPILE` | 标记编译失败（`details.diagnostics[]`） |
| `LIVE_RELOAD` | 构建/加载/重建失败（旧 UI 保留） |
| `LIVE_SIM` | 模拟器进程/协议错误 |
| `LIVE_SCREENSHOT` | 截图失败 |
| `LIVE_SCENARIO` | 场景运行失败 |
| `LIVE_COVERAGE` | 覆盖率不足，拒绝批准 |
| `LIVE_APPROVE` | 回执/哈希/会话不一致 |
| `LIVE_INTERNAL` | 未预期错误 |

## 3. 端点

### `GET /api/status`

```json
{
  "ok": true,
  "session": {"id": "live-20261214-215000-ab12", "started_at": "...", "pid": 12345},
  "project": "/abs/project",
  "stage": "live",
  "markup_version": 1,
  "lvgl_version": "9.5.0",
  "spec_sha256": "...",
  "ui_bin_sha256": "...",
  "build_sha256": "...",
  "reload": {"last_ms": 42, "ok": true, "count": 7},
  "sim": {"running": true, "pid": 12346, "fps": 60},
  "errors": []
}
```

### `GET /api/frame.png?screen=<id>&set=a:b,c:d`

返回当前真实 LVGL 帧（PNG，逻辑分辨率 × DPR=1）。`screen`/`set` 为可选调试覆盖；
默认当前屏/当前状态。失败 → `LIVE_SCREENSHOT`。

### `GET /api/state`

```json
{"ok": true, "screen": "home", "screen_index": 0,
 "subjects": {"target_c": 21, "child_lock": false, "status": ""},
 "seq": 42}
```

### `GET /api/tree`

```json
{"ok": true, "screens": [
  {"id": "home", "root": "home_root", "widgets": [
    {"name": "temp_value", "type": "label", "parent": "home_root", "children": [],
     "rect": [16, 16, 448, 80], "node": 3}
  ]}
]}
```

### `GET /api/log?since=<seq>&limit=<n>`

```json
{"ok": true, "entries": [
  {"seq": 41, "t": "...", "kind": "cmd", "name": "TEMP_UP", "arg": 0},
  {"seq": 42, "t": "...", "kind": "state", "name": "target_c", "value": 22}
]}
```

### `GET /api/perf`

```json
{"ok": true, "heap_used": 12345, "heap_free": 654321,
 "frame_p50_us": 900, "frame_p95_us": 1400, "fps": 60.0}
```

### `GET /api/coverage`

```json
{"ok": true,
 "interactive_widgets": 13, "exercised": 13,
 "commands": 4, "events": 4, "scenarios": 6,
 "items": [
   {"kind": "widget", "id": "btn_plus", "screen": "home", "exercised": true, "via": "trace"},
   {"kind": "command", "id": "TEMP_UP", "exercised": true, "via": "trace"}
 ],
 "waivers": []}
```

### `POST /api/send`

```json
{"kind": "cmd|event|tap|set|state|screen", "name": "TEMP_UP", "value": 0}
```

- `cmd`/`event`：投递到 bus；`tap`/`set`：模拟控件交互；`state`：直接写 subject（调试用，标记为 synthetic）；`screen`：强制切屏。
- 响应：`{"ok":true,"state":{...}}`。

### `POST /api/replay`

```json
{"steps": [{"cmd": "GO_SETTINGS"}, {"set": "brightness_slider", "value": 40},
           {"expect": {"subject": "brightness", "value": 40}}]}
```

- 复用 scenario 步骤格式；`expect` 在回放中校验。响应：
  `{"ok":true,"pass":true,"checks":3,"failures":[],"trace":{...}}`。

### `POST /api/scenario/run`

```json
{"name": "temp_buttons"}
```

响应同 replay；失败返回 `LIVE_SCENARIO` 且 `details.failures[]`。

### `POST /api/scenario/record`

```json
{"action": "start"}
{"action": "stop", "save": "design/traces/live-20261214-215500.json"}
```

- 开始记录后，控制台把人类真实 TAP/SET/cmd/event/state 写入 trace。
- `stop` 返回 `{"ok":true,"file":"...","sha256":"...","steps":42}`；文件格式复用 scenario 步骤。

### `POST /api/screenshot`

```json
{"name": "home_idle", "screen": "home", "set": {"target_c": 22}}
```

保存到 `design/shots/<name>.png` + `index.json`（含 spec/ui_bin/build 哈希）。
响应：`{"ok":true,"file":"...","sha256":"...","width":480,"height":480}`。

### `POST /api/inspect`

```json
{"x": 240, "y": 320}
```

响应：

```json
{"ok": true, "node": 7, "id": "btn_plus", "type": "button", "screen": "home",
 "rect": [319, 327, 64, 64],
 "props": {"text": "+"}, "style": {"bg_color": "accent"},
 "bind": null, "events": [{"on": "click", "cmd": "TEMP_UP"}],
 "source": {"file": "design/app.ui.xml", "line": 42, "column": 9}}
```

### `POST /api/spec/apply`

结构化编辑（检查器/AI 用），原子应用：

```json
{"ops": [
  {"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"},
  {"op": "set-style", "node": "temp_value", "name": "font", "value": "h2"}
]}
```

- 支持：`set-attr` / `remove-attr` / `set-style` / `add-node` / `remove-node` / `move-node` / `set-bind` / `set-event`（v1 最小集）。
- 响应：`{"ok":true,"spec_sha256":"...","diagnostics":[],"reload":{"ok":true,"ms":38}}`。
- 失败：`LIVE_COMPILE` + `diagnostics[]`（`UIxxx` 带文件:行:列）；**不修改**标记。

### `POST /api/reload`

```json
{"reason": "manual"}
```

强制重编译 + 重建当前屏；失败保留旧 UI。响应同 status.reload。

### `POST /api/approve`

仅由人类在控制台点击/输入短语后调用；Agent/MCP 不能调用。

```json
{"phrase": "用户的批准原话", "reviewer": "human", "checklist": ["home", "settings"]}
```

服务端校验：编译/构建哈希、覆盖率（或 waivers）、trace、会话 nonce，然后写
`design/approved/receipt.json`。响应：`{"ok":true,"receipt":"...","sha256":"..."}`。

### `POST /api/close`

关闭会话（保存 trace 可选）。响应 `{"ok":true}`。

## 4. 回执 `design/approved/receipt.json`

```json
{
  "schema": "aiui.live_receipt/1",
  "spec_sha256": "...",
  "ui_bin_sha256": "...",
  "build_sha256": "...",
  "markup_version": 1,
  "lvgl_version": "9.5.0",
  "screens": [{"id": "home", "shot_sha256": "...", "reviewed": true}],
  "coverage": {"interactive_widgets": 13, "exercised": 13,
               "commands": 4, "events": 4, "scenarios": 6, "waivers": []},
  "trace": {"file": "design/traces/....json", "sha256": "..."},
  "phrase": "用户的批准原话",
  "reviewer": "human",
  "channel": "live-console",
  "session": {"id": "...", "nonce": "...", "started_at": "...", "approved_at": "..."},
  "created_at": "..."
}
```

批准规则（服务端强制）：

1. `spec_sha256` / `ui_bin_sha256` / `build_sha256` 与当前会话一致；
2. 每个屏幕有 shot 且 `reviewed=true`；
3. 覆盖率完整，或每个未覆盖项都有显式 waiver（用户确认）；
4. trace 存在且哈希匹配；
5. `phrase` 非空、`reviewer` 非空、`channel=live-console`；
6. 会话 nonce 未使用/未过期（默认 30 分钟）。

`design approve --receipt <file>` 只校验并冻结；MCP 无批准入口，只能
`aiui_design_request_approval` 返回控制台 URL。

## 5. CLI / MCP 映射

| CLI | MCP | 作用 |
|---|---|---|
| `aiui live` | — | 启动会话 |
| `aiui live status` | `aiui_live_status` | 状态 |
| `aiui live send` | `aiui_live_send` | cmd/event/tap/set/state |
| `aiui live shot` | `aiui_live_shot` | 截图 |
| `aiui live scenario` | `aiui_live_scenario` | 运行/录制 |
| `aiui live inspect` | `aiui_live_inspect` | 点选控件 |
| `aiui live apply` | `aiui_live_apply` | 结构化编辑 |
| — | `aiui_design_request_approval` | 返回控制台 URL（不写状态） |
| `aiui design approve --receipt` | — | 人类回执批准 |

## 6. 安全边界

- 默认只监听 loopback；无远程访问。
- 会话 nonce 只存在服务端内存，不落盘；回执写入后可审计。
- 回执不是密码学签名：目标是防"顺手/疏忽/Agent 自批"，并留下可审计 trace；
  对抗本机恶意进程不在范围内。
- Agent 可以调用 `send/replay/apply`，但**不能** `approve`；`approve` 端点要求
  人类在控制台输入短语，且服务端记录 `channel=live-console`。

## 7. 版本

- `LIVE-API v1` 与 `UI-BIN v1` 绑定；新增端点向后兼容，破坏性变更升 `/v2`。
- 所有响应带 `schema` 的端点（receipt）必须拒绝未知 `schema`。
