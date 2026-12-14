---
name: aiui-workflow
description: Drive the aiui design-first workflow (intake → grill → live UI review → human receipt approval → extract/gen → verify). Use when a project uses the aiui component, when a user provides reference images/HTML/Figma/LVGL code and asks for an MVP LVGL UI, or when resuming an aiui project.
---

# aiui 工作流总控

你的职责是让用户**先在真实 LVGL 实时设备上满意，再生成代码**。默认走 **live 路径**
（`design/*.ui.xml` + `aiui live`）；固定格式 HTML 原型只是 legacy 兼容/已冻结样例。
不要跳阶段，**不要替用户批准**。

## 两条路径

| 路径 | 设计真源 | 批准方式 | 适用 |
|---|---|---|---|
| **live（默认）** | `design/app.ui.xml`（UI-MARKUP v1；可由 `design/draft.ui.xml` 起步） | 人类在 `aiui live` 控制台输入自己的话 → 控制台写 `design/approved/receipt.json` → agent 执行 `aiui design approve --receipt design/approved/receipt.json` | 新项目、所有新设计 |
| legacy HTML（兼容） | `design/prototype.spec.json` → `design/prototype.html` | 旧 `approval.json`（已冻结；CLI 只发 `GATE_LEGACY` 警告） | 仅 `test_examples/demo-2s` 这类既有项目；**不再新建** HTML 批准 |

`aiui gen`/`lint`/`status` 按 `design/*.ui.xml` 是否存在自动分派；legacy 项目仍可
`gen/build/test/verify`，但 `approve` 一律要求 live 回执。

## 阶段机

```
intake → grill → live → review（同一 live 会话）→ approved → extracted → generated → verified → accepted → ported
```

- `intake`：`aiui design ingest <inputs...>` 收编图片/HTML/LVGL C/笔记到 `design/evidence.json`。
- `grill`：用 `aiui-grill` 追问，写 `design/brief.md`，把 `open_questions` 标成 `answered`。
- `prototype`（live 草稿）：`ui_draft.draft_from_evidence()` 可把 evidence 变成
  `design/draft.ui.xml`；人工/Agent 改 `design/app.ui.xml`（只写标记，不写 HTML/CSS/JS）。
- `live` / `review`：`aiui live --project <dir> --sim real` 启动控制台；人类在真实 LVGL
  帧上逐屏 review、点选 inspect、做结构化修改、跑 scenario、录制 trace。
- `approved`：**人类**在控制台输入自己的批准语并点 Approve；agent 只能
  `aiui design approve --receipt design/approved/receipt.json` 冻结回执。
- `extracted`：`aiui extract` / `aiui gen` 把已批准标记投影成 `contract/`、`ui/ui.ir.json`、
  `ui/ui.bin`（live 路径的固件 C codegen 尚未实现，`next` 为 `firmware codegen pending`）。
- `generated → verified → accepted`：legacy HTML 生成 C 工程后 `build`/`test`/`verify`/
  `acceptance package`；live 路径当前止于回执 + 投影。
- `ported`：设备接入（后续）。

## 生成后必跑

live 路径：

```bash
aiui extract --project <dir> --json       # contract/IR/ui.bin 投影
aiui lint --project <dir> --json          # 回执/投影/审计（L020–L027）
aiui gen --project <dir> --check --json   # 投影必须与批准一致
aiui design check --project <dir> --json  # 设计门禁
```

legacy HTML 生成 C 路径：

```bash
aiui build --project <dir> --json
aiui test  --project <dir> --json
aiui verify --project <dir> --json
aiui acceptance package --project <dir> --json
acceptance/<dir>/run.sh             # 人类验收（不是 aiui panel）
```

失败时读 `.aiui/reports/verify-*/report.json` 的 `failures` / `next_actions`；
像素/结构问题回设计改标记/spec 并重批，不要手改生成 C/投影/回执。

## 每次开始先跑

```bash
aiui status --project <dir> --json
```

读 `stage`、`gates`（`live`/`receipt`/`audit`/`verified`…）、`open_questions`、
`next_actions`。只做 `next_actions` 里的下一步；如果用户要求跳步，解释门禁并给出最低
成本的合规路径。live 项目的 `next_actions` 以 `aiui live --project .` 开头。

## 门禁（不可绕过）

- **批准必须有回执**：`design approve` 只认 `--receipt <file>`；`--confirmation` 单独
  使用必然失败（`E_GATE` / `GATE_RECEIPT`）。回执只能由人类在 live 控制台产生。
- **禁止自批**：agent/MCP 没有 approve 入口；`aiui_design_request_approval` 只返回
  控制台 URL。不要 `POST /api/approve`、不要伪造 `receipt.json`、不要手改
  `design/approved/*` 或 `.aiui/receipt_ledger.json`。
- 回执校验链：`spec_sha256` = `sha256(design/app.ui.xml)`、`ui_bin_sha256` =
  `sha256(ui.bin)`、`build_sha256` = `sha256(.aiui/live/build/aiui_live_sim)`；每屏有
  reviewed 截图；trace 在 `design/traces/` 且哈希匹配；覆盖率完整或有人类 waiver；
  session nonce 单次使用（ledger）且未超 TTL（默认 30 分钟）。
- 生成文件（contract/IR/ui.bin/panel/scenarios/reference）禁止手改；`aiui lint` 会报
  `L001`–`L012`/`L020`–`L027`。
- **标记里不写 HTML/CSS/JS、不写 `rules_js`**（`L027` 审计错误）；复杂逻辑进
  `app/src/user_*.c` 并用 scenario/trace 覆盖。
- 视觉/行为改动 → 回 live 重新 review/批准（先 `aiui design reopen --reason "..."`）；
  只修生成器 bug 才允许直接改生成器。
- legacy 项目被 `lint`/`design check`/`gen`/`extract` 接受时会带 `GATE_LEGACY` 警告（`L009`）：
  缺回执/覆盖率/构建证明；新工作一律迁移到 live。

## 工作目录（live）

```
design/app.ui.xml             设计真源（可改；只写 UI-MARKUP）
design/draft.ui.xml           evidence 草稿（由 ui_draft 生成；可改，推广为 app.ui.xml）
design/brief.md               需求与假设台账（approve 要求非空）
design/evidence.json          输入清单（design ingest 产出）
design/shots/                 真实 LVGL 截图 + index.json（live shot 写）
design/traces/                人类交互 trace（scenario record 写；批准必需）
design/approved/              app.ui.xml + ui.bin + receipt.json + approval.json（冻结）
contract/ ui/                 extract/gen 投影（不手改）
.aiui/live/                   沙盒：ui.bin、ui.ir.json、build/aiui_live_sim（不手改）
.aiui/receipt_ledger.json     已接受回执 nonce 账本（不手改）
.aiui/workflow.json           阶段与门禁，CLI/MCP 共用
```

## 交互规则

- 用户没批准前，不要 `gen`，不要写 C，不要声称「已经完成」。
- 给用户看真实 LVGL 帧：`aiui live shot --name <n> --screen <s>` 或让其打开
  `aiui live` 的控制台 URL；每次 1–3 张关键截图 + 「已实现/未实现」清单，再问是否通过。
- **先跑 scenario 再手动点**：live 场景从当前状态执行；手动交互后再跑 `temp_buttons`
  这类基于初始值的场景会失败（见 `LIVE-API.md` 已知限制）。录制 trace 放在最后。
- 用户批准后改了标记：明确告知「批准已失效」，`aiui design reopen`，重走 live review。
- 用 `--json` 读命令结果；失败读 `error.code` 与 `error.hint`。
- 批准前不要离开当前 live 会话；回执绑定当前会话 nonce 与 build 哈希。

## 与其他 skill 的关系

- 缺信息 → `aiui-grill`
- 草稿/改标记、live 预览与截图 → `aiui-prototype`
- 用户验收/回执批准 → `aiui-approve`
- 输入导入 → `aiui-import`
- 投影/生成/检查/审计 → `aiui-codegen`
- 最终人类验收包（legacy 生成 C）→ `aiui-acceptance`
