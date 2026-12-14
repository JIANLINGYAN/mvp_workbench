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
- 端口默认 `8787`；`--port 0` = 随机端口。人类模式打印 `aiui live: http://127.0.0.1:<port>/`；
  `--json` 模式先打印一行 JSON banner（`{"ok":true,"url":"http://127.0.0.1:<port>/",...}`）
  再继续 serve，便于后台任务/CI 解析。
- 会话把预览构建放在 `.aiui/live/`，**不写正式投影**；正式 `gen` 仍由回执门禁。
- 一个进程一个 active db/view（与 `lvgl_view` 相同限制）。
- `--sim auto`（默认）：有 `design/*.ui.xml` 时走真实数据驱动沙盒；`--sim real` 强制
  真实沙盒；`--sim stub` 仅用进程内规则模拟（无 C 构建，测试/离线用）。
- 真实沙盒产物（`--sim real/auto`，全部在 `.aiui/live/` 下）：
  `.aiui/live/ui.bin`、`.aiui/live/ui.ir.json`、`.aiui/live/contract/…`、
  `.aiui/live/app/…`、`.aiui/live/sim/…`、`.aiui/live/build/aiui_live_sim`
  （构建哈希进回执；见 §8）。
- 控制台：`/` 是自包含控制台；`/console` 与 `/console/*` 附加提供
  `middleware/tooling/devpanel/static/` 的共享控制台资源（点击命中、编辑文本/样式/
  主题 token、显示 `UIxxx` 诊断），`/` 仍保持独立可用。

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

> 真实沙盒的 `--sim auto/real` 用 `.aiui/live/build/aiui_live_sim` 产生真实 LVGL 帧
> （不是浏览器渲染/占位 PNG）；`--sim stub` 只返回规则模拟的帧。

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
 "source": {"file": "design/app.ui.xml", "line": 42, "column": 9},
 "markup": {"tag": "button", "attrs": {"text": "+", "cmd": "TEMP_UP"},
            "style_attrs": {}, "style_attr_by_key": {...}, "theme": {...}}}
```

- `source` 是权威标记位置（`file:line:column`，由 A 前端给出）；`props`/`style`/`bind`/
  `events` 来自规范 IR；`rect` 来自当前控件树。
- 附加字段 `markup`（v1 最小集之外的增量）：`tag`、`attrs`、`style_attrs`、
  `style_attr_by_key`（IR style key → 标记属性名）、`theme`（tokens），供控制台做
  属性/样式/token 编辑。
- 命中按控件树自顶向下逆序；点按钮中心可能落在其子 label 上。要命中按钮本身，用
  `GET /api/tree` 的 rect 取按钮内、子控件之外的坐标（如 `rect[0]+1, rect[1]+1`）。
- 无控件命中或坐标非整数 → `LIVE_BAD_REQUEST`（带 `x`/`y`/提示）。

### `POST /api/spec/apply`

结构化编辑（检查器/AI 用），原子应用：

```json
{"ops": [
  {"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"},
  {"op": "set-style", "node": "temp_value", "name": "font", "value": "h2"}
]}
```

- 支持 ops：`set-attr` / `remove-attr` / `set-style` / `set-bind` / `set-event` /
  `set-token` / `add-node` / `remove-node` / `move-node`。
  - `set-token`：`{"op":"set-token","name":"accent","kind":"color","value":"#22cc88"}`
    （`kind` = `color|font|radius|space`；同名 token 有歧义时必填；`field` 默认 `value`）。
  - 其余 op 的 `node` 为目标控件稳定 id（`add-node` 用 `parent`）；完整语义见
    `middleware/generator/aiui/inspect.py` 文档字符串。
- 响应：`{"ok":true,"changed":true,"spec_sha256":"...","ir_sha256":"...",
  "diagnostics":[],"reload":{"ok":true,"ms":16,"reason":"spec-apply","count":N}}`；
  `spec_sha256` = 新标记字节的 sha256（与 `/api/status` 同一定义）。
- 失败语义（原子）：整批 ops 先在内存应用并重新编译；任一 op 非法或编译失败则
  **不写标记**、旧 UI 保留：
  - 未知 op / 未知目标 / 未知 token / 缺参数 → `LIVE_BAD_REQUEST`；
  - 标记或编译校验失败 → `LIVE_COMPILE` + `diagnostics[]`（`UIxxx` 带 file:line:column）。
- 热重载边界：`set-attr`/`remove-attr`/`set-style`/`set-bind`/`set-event` 与颜色/尺寸/
  radius/space token 只改 `ui.bin` → 向运行中的 sim 发 `RELOAD`（C 的
  `aiui_ui_reload` + 重建当前屏，保留 subject 值与当前屏）；契约/schema、rules/nav、
  主题字体表等改动会重建沙盒 C 并重启 sim，再回放 subject/屏（见 §8）。`reload.ms`
  是本次「编译 + 重建/重启」的实测毫秒（目标 `<100 ms`）。

### `POST /api/reload`

```json
{"reason": "manual"}
```

强制重编译 + 重建当前屏；失败保留旧 UI 与旧 db（`reload.ok=false`，`last_good=true`；
`LIVE_COMPILE` 时标记文件不会被 API 回滚——手动改坏标记时请修回或用 `apply` 原子编辑）。
响应同 `status.reload`。

### `POST /api/approve`

仅由人类在控制台点击/输入短语后调用；Agent/MCP 不能调用。

```json
{"phrase": "用户的批准原话", "reviewer": "human", "checklist": ["home", "settings"]}
```

服务端校验后写 `design/approved/receipt.json`。响应：
`{"ok":true,"receipt":"design/approved/receipt.json","sha256":"..."}`。

控制台强制（缺一 → `LIVE_APPROVE` / `LIVE_COVERAGE`，不写回执）：

- 每屏都有 reviewed 截图，且 shots index 的 `spec_sha256` 等于当前标记哈希；
- 有非空 trace（`design/traces/*.json`），存在且哈希匹配；
- 覆盖率完整（每个交互控件/命令/事件被 scenario/trace 覆盖），或每个未覆盖项都有
  人类确认的 waiver（`by` 非空且非 agent）；
- 当前会话 nonce 未使用、未超 TTL（默认 30 分钟，`--receipt-timeout` 分钟）；
- 同一会话第二次 approve → `LIVE_APPROVE`（一个 nonce 只发一张回执）；
- 回执 `phrase` 非空、`reviewer` 非空、`channel=live-console`。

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
  "screens": [{"id": "home", "shot_sha256": "...", "reviewed": true,
               "file": "design/shots/home_idle.png"}],
  "coverage": {"interactive_widgets": 13, "exercised": 13,
               "commands": 4, "events": 4, "scenarios": 6, "waivers": []},
  "trace": {"file": "design/traces/....json", "sha256": "...", "steps": 2},
  "phrase": "用户的批准原话",
  "reviewer": "human",
  "channel": "live-console",
  "session": {"id": "...", "nonce": "...", "started_at": "...", "approved_at": "..."},
  "created_at": "..."
}
```

批准规则（服务端 + 冻结门禁双重强制）：

1. `spec_sha256` / `ui_bin_sha256` / `build_sha256` 与当前标记、确定性 `ui.bin`、
   `.aiui/live/build/aiui_live_sim` 一致；占位哈希（`build-pending`/`ui-bin-pending`）
   视为伪造（`GATE_ARTIFACT_FORGED`）；
2. 每个屏幕有 shot 且 `reviewed=true`，shots index 携带同一组哈希，截图字节同时匹配
   index 与回执；
3. 覆盖率完整（计数与当前设计一致），或每个未覆盖项都有显式 waiver（人类 `by` 非空且
   非 agent）；waiver 只豁免覆盖率，不豁免结构/占位文本/`rules_js`；
4. trace 在 `design/traces/` 下存在、哈希匹配、录于同一设计（有 `spec_sha256` 时），且
   只引用存在的 widget/command/event/subject；
5. `phrase` 非空、`reviewer` 非空、`channel=live-console`；
6. 会话 nonce 未使用/未过期（默认 30 分钟）；`started_at <= approved_at`；回执年龄
   在 TTL 内；nonce 未出现在 ledger；
7. 静态审计（L020–L027）0 error、无 blocking 未答问题、`design/brief.md` 非空。

`design approve --receipt <file>` 只校验并冻结（`--dry-run` 只检查、不写、不消耗
nonce）；MCP 无批准入口，只能 `aiui_design_request_approval` 返回控制台 URL。
`--confirmation` 单独使用被拒绝：`E_GATE`，details 含 `gate: GATE_RECEIPT`。

### 4.1 `approval.json`（`design approve --receipt` 写出）

```json
{
  "version": 2,
  "mode": "live",
  "component_version": "aiui 0.3.0 (proto 1, ir 1, contract 2)",
  "receipt_sha256": "…", "receipt": "design/approved/receipt.json",
  "spec_sha256": "…", "markup": "design/app.ui.xml", "markup_sha256": "…",
  "ui_bin_sha256": "…", "build_sha256": "…",
  "coverage": {"interactive_widgets": 7, "exercised": 7, "commands": 4, "events": 4,
               "scenarios": 6, "waivers": []},
  "screens": [{"id": "home", "shot_sha256": "…", "file": "design/shots/home_idle.png"}],
  "shots": {"home": "…", "settings": "…"},
  "phrase": "人类原话", "reviewer": "human", "channel": "live-console",
  "session": {"id": "…", "started_at": "…", "approved_at": "…"},
  "approved_by": "human", "confirmation": "人类原话",
  "created_at": "…", "warnings": []
}
```

冻结目录：`design/approved/{app.ui.xml, ui.bin, receipt.json, approval.json}`；不写
`prototype.html`。`design approve --receipt <任意路径>` 会把回执复制/规范化为
`design/approved/receipt.json`，并把其哈希记入 `approval.json.receipt_sha256`。

### 4.2 回执账本 `.aiui/receipt_ledger.json`

`design approve --receipt` 成功登记（`version: 1`, `receipts[]`）：`nonce`、
`receipt_sha256`、`session_id`、`approved_at`、`markup_sha256`、`ui_bin_sha256`、
`build_sha256`。同一 nonce 再次用于批准/回放 → `GATE_RECEIPT` /`GATE_ARTIFACT_FORGED`；
账本与 `design/approved/` 一起审计，**不要手改**。

### 4.3 TTL / 会话 / trace 规则

- 会话 TTL：默认 **30 分钟**；`aiui live --receipt-timeout <分钟>` 调控制台会话窗口
  （`SESSION_TTL`），超时后 `POST /api/approve` → `LIVE_APPROVE`，需重开 live 会话重审。
- CLI 校验回执年龄用 `AIUI_RECEIPT_TTL_MINUTES`（默认 30，最小 1）；`approved_at` 过旧、
  `started_at > approved_at`、时间戳过于未来（>300 s）→ `GATE_RECEIPT`。
- trace：`aiui live scenario --record start` → 交互（`send`）→
  `--record stop --save design/traces/<name>.json`；schema `aiui.live_trace/1`，含
  `session`、`spec_sha256`（停止时设计哈希）、`started_at`/`stopped_at`、`steps`。
  回执 `trace` 带 `file`、`sha256`、`steps`；批准必须引用 `design/traces/` 下存在且
  哈希匹配的 trace。
- 覆盖率 = 设计声明的 scenario + 本次会话交互 + `--trace` 传入/`design/traces/` 中
  同一设计的 trace 步骤。

### 4.4 门禁错误码（回执 / 构建链 / 审计 / legacy）

| code | 触发 | 处理 |
|---|---|---|
| `GATE_RECEIPT` | 回执缺失/字段/schema/哈希链/session/trace/覆盖率/ledger 不符；`--confirmation` 单独批准；legacy 项目用 `--receipt` | 让人类重新在控制台批准；不要伪造/手改；legacy 迁移到 live |
| `GATE_ARTIFACT_FORGED` | 占位或伪造的 `ui.bin`/build/截图/回执、被调包的 approved 文件、重放 nonce | 重新构建并重批 |
| `GATE_SHOTS` | 截图缺失、shots index 与回执不一致、截图被改 | 重新 `live shot` 并批准 |
| `GATE_STALE` / `GATE_CORRUPT` / `GATE_APPROVED` | 工作标记/批准产物过期/损坏/未批准 | 重走 live review → 回执 → `design approve --receipt` |
| `GATE_AUDIT` | 静态审计错误（`L020`–`L027`） | 修标记/补 scenario/trace；只有覆盖率可用人类 waiver |
| `GATE_LEGACY` | legacy HTML 批准（无回执/覆盖率/构建证明）；`lint` 中同时以 `L009` 警告出现 | 计划迁移到 live；不阻断 legacy 兼容校验，但不新增 legacy 批准 |
| `L009` | `lint` 的 legacy 警告（`GATE_LEGACY` 的 lint 形式） | 同上 |

## 5. CLI / MCP 映射

| CLI | MCP | 作用 |
|---|---|---|
| `aiui live [--sim auto/real/stub]` | — | 启动会话（MCP 不启动会话；`aiui_live_*` 只代理） |
| `aiui live status` | `aiui_live_status` | 状态 / 哈希 / reload / sim |
| `aiui live send` | `aiui_live_send` | cmd/event/tap/set/state/screen |
| `aiui live shot` | `aiui_live_shot` | 真实帧截图 |
| `aiui live scenario` | `aiui_live_scenario` | 运行 / 录制 trace |
| `aiui live inspect` | `aiui_live_inspect` | 点选控件 → 源码位置 |
| `aiui live apply` | `aiui_live_apply` | 结构化编辑（原子 + 热重载） |
| — | `aiui_design_request_approval` | 只返回 `console_url`（+ 会话探测）；不写状态、不批准 |
| `aiui design approve --receipt` | — | 人类回执批准（唯一批准入口） |
| `aiui design approve --confirmation` | — | **被拒绝**（`E_GATE` / `GATE_RECEIPT`） |
| `aiui design reopen` | `aiui_design_reopen` | 撤销批准/回执失效 |

MCP 共 **28 个工具**：21 个 CLI 工具 + `aiui_design_request_approval` + 6 个
`aiui_live_*`；**没有 approve 工具**。`aiui_live_*` 的 `url` 参数默认
`$AIUI_LIVE_URL` 或 `http://127.0.0.1:8787`。`aiui live --json` 打印单行 banner 后继续
serve，供后台/CI 解析。

## 6. 安全边界与威胁模型

- 默认只监听 loopback；`--host` 非 loopback 必须显式 `--allow-remote`；无远程访问。
- 会话 nonce 只存在服务端内存，不落盘；回执写入后由 `.aiui/receipt_ledger.json`
  保证单次使用、可审计。
- **回执不是密码学签名**：目标是防「顺手/疏忽/Agent 自批」并留下可审计 trace +
  ledger。能改写 `design/approved/*` 与 `.aiui/receipt_ledger.json` 并手造完整回执的
  本机进程仍可伪造整条批准记录——那是审批日志篡改，不在范围内；ledger 与回执同目录
  审计让篡改可见。
- Agent 可以调用 `send`/`replay`/`scenario`/`apply`，但**不能** `approve`；`approve`
  端点要求人类在控制台输入短语，服务端记录 `channel=live-console`。
- 没有 CLI/MCP 自批入口：`design approve` 只认 `--receipt`；`--confirmation` 单独
  使用被拒绝；MCP 只有 `aiui_design_request_approval`（返回 URL，不写状态）。
- nonce 单次使用 + TTL（默认 30 分钟）+ 哈希链（标记 / 确定性 `ui.bin` / 真实
  `aiui_live_sim` 构建）+ reviewed 截图 + trace + 覆盖率/waiver + ledger，任一不符
  即 `GATE_RECEIPT` / `GATE_ARTIFACT_FORGED` / `GATE_SHOTS` / `GATE_AUDIT`。
- legacy HTML 批准仅保留旧哈希校验并显式发 `GATE_LEGACY`（lint `L009`）；不再新增
  legacy 批准（`approve` 要求 live 标记 + 回执）。

## 7. 版本

- `LIVE-API v1` 与 `UI-BIN v1` 绑定；新增端点向后兼容，破坏性变更升 `/v2`。
- 所有响应带 `schema` 的端点（receipt）必须拒绝未知 `schema`。

## 8. live 沙盒实现状态、性能与已知限制

### 8.1 沙盒（workstream D）

- 入口：`aiui live --sim real`（或默认 `--sim auto` 且有 `design/*.ui.xml`）→
  `aiui/live.py:start_server()` 注入 `LiveSession` 的 transport/hash 钩子。
- 流程：`design/*.ui.xml` → A 编译 → 规范 IR → B 序列化 `ui.bin` → 沙盒 C 工程
  （contract_gen + app_model/presenter + C loader `ui_data.c`）→ 真实 SDL/LVGL
  `aiui_live_sim`；`RELOAD` 管道命令触发热重载。
- 沙盒目录：`.aiui/live/{design,ui.ir.json,ui.bin,contract,app,sim,build/aiui_live_sim,frame.png}`；
  不写正式 `contract/`/`ui/`/`build/`，也不写 `design/approved/`（回执/批准由 CLI 写）。
- 哈希：`spec_sha256 = sha256(design/app.ui.xml)`、`ui_bin_sha256 = sha256(ui.bin)`、
  `build_sha256 = sha256(.aiui/live/build/aiui_live_sim)`；回执/批准链使用同一组值。
- 构建：`aiui build` 的工具链发现（便携 `tools/bin` → 系统 cmake/gcc；LVGL 9.5.0 取自
  `AIUI_LVGL_DIR` → `tools/opt/lvgl-9.5.0` → 项目 `.aiui/vendor/lvgl/9.5.0` → 组件
  vendor）。

### 8.2 性能（可复现基准）

`python3 middleware/tooling/scripts/bench_live.py`（临时工程 = `test_examples/ui-markup/app.ui.xml`，
真实 SDL/LVGL，`--samples 9`；本机两次实测）：

| 指标 | 数值 |
|---|---|
| 冷启动（沙盒 C 编译 + sim 启动） | 13.2–13.6 s |
| 宿主编译 A+B（中位数） | 3.4 ms（A 3.04–3.06 ms + B 0.34–0.35 ms） |
| 属性/样式/颜色 token 编辑 → 热重载 `reload.last_ms` | 中位数 18–20 ms，最大 23–28 ms（两次样本：15/17/20/23/22/20/17/28/15 与 20/22/20/23/17/15/18/15/18；墙钟中位数 18.2–20.8 ms） |
| 契约/schema 编辑（`max="30"→"35"`）→ 重建沙盒 C + 重启 sim | 1.11–1.16 s |

- 目标 `<100 ms`；`middleware/tests/python/test_live.py`（`AIUI_TEST_TOOLCHAIN=1`）另测
  中位 18–21 ms / 最大 23 ms（D 的早期记录 19.5 ms 中位）。
- 重载成本主要在 C 侧 `aiui_ui_reload` + 重建当前屏；宿主 A+B 仅 ~3 ms。
- 契约/schema/rules/nav/主题字体改动必须重建 C 并重启 sim（~1 s），不属于 `<100 ms`
  热重载路径；状态/当前屏会回放。

### 8.3 已知限制（当前里程碑）

- **无图片/外部字体**：真实沙盒的字体 resolver 用内置 Montserrat（14/28 最近档），
  不加载 `assets/` 图片/自定义字体；`ui.bin` 的 ASSETS 段与 `ui_assets_gen` 由生成的
  C 工程/后续固件路径使用，live 沙盒暂为 asset-free。不要用 live 真实帧判断图片/自定义
  字体像素。
- **场景从当前状态执行**：`POST /api/scenario/run` 与 `live scenario` 在当前
  subject/屏状态上执行，不会自动 reset。请**先跑 scenario，再手动交互/录 trace**；
  手动交互后重跑 `temp_buttons`（期望 `target_c` 从 21 递增）会失败。暂无 reset 端点；
  重跑前可用 `send` 的 `cmd`/`event`/`state`/`screen` 恢复初始值。后续可加
  `POST /api/reset`（已知缺口）。
- **demo-2s 保持 legacy**：`test_examples/demo-2s` 是冻结的 HTML 样例（资产/字体迁移
  风险），不迁到 UI-MARKUP；live 验收用 `test_examples/ui-markup`。
- **固件 C codegen 未实现**：live 项目 `gen` 只打包 contract/IR/`ui.bin`，`next` 为
  `firmware codegen pending`；`build/test/verify/acceptance package` 仍只服务 legacy
  生成 C 路径。
- **回执/批准非密码学签名**、TTL 默认 30 分钟（见 §4.3、§6）。

### 8.4 live 验收命令（CI 同一命令）

```bash
python3 middleware/tooling/scripts/live_smoke.py
```

脚本在临时工程里跑：复制 `test_examples/ui-markup/app.ui.xml` → `aiui live --sim real`
→ 6 个 scenario（25 checks）→ `GET /api/tree` + `live inspect` 命中 `btn_plus` 源码位置
→ 3 次 `live apply`（`set-attr` / `set-token` / `set-attr`，本机 reload 约 13–18 ms）→ 坏编辑
`LIVE_COMPILE` 且标记字节不变 → `home_idle`/`settings_idle` 真实截图 → 录制 trace →
`POST /api/approve`（人类步骤；二次批准被拒）→ `aiui design approve --receipt` →
断言 `receipt.spec_sha256 == sha256(app.ui.xml)`、`ui_bin_sha256 == sha256(.aiui/live/ui.bin)`、
`build_sha256 == sha256(.aiui/live/build/aiui_live_sim)`、trace/ledger/截图/approval.json
哈希 → `extract` → `lint` → `gen --check`（`up_to_date=true`）→ `design check`（绿）。
`--keep` 保留临时工程；`AIUI_SMOKE_RELOAD_LIMIT_MS` 调 reload 断言阈值（默认 100）。
