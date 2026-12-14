---
name: aiui-approve
description: Present the live aiui UI for explicit human approval, have the human approve in the live console, then freeze the receipt with aiui design approve --receipt (or reopen after changes). Use only when the live UI has been rendered and the user is reviewing it. Never approve on the user's behalf.
---

# aiui approve：人类在 live 控制台点头，agent 只冻结回执

**铁律：批准只能由人类完成。** Agent 不能 `POST /api/approve`、不能伪造/手写
`receipt.json`、不能把 `--confirmation` 当批准；`--confirmation` 单独使用会被
`E_GATE` / `GATE_RECEIPT` 拒绝。MCP 没有 approve 工具。

## 前置

live 项目（`design/app.ui.xml`）先确认：

```bash
aiui status --project <dir> --json          # next_actions 以 aiui live 开头
aiui lint --project <dir> --json            # 静态审计 L020–L027 先清零（可先跑，缺投影时先 extract）
```

`brief.md` 非空、无 blocking 未答问题、标记编译 0 error、覆盖率可解释（每个交互控件/
命令/事件被 scenario 或 trace 覆盖，或有人类确认的 waiver）。

## 给用户看的材料

1. 真实 LVGL 帧：`aiui live shot --name <n> --screen <s> --json`，或让用户打开
   `aiui live` 打印的控制台 URL（`/`）。
2. 一段「已实现 / 未实现 / 假设」清单（来自 `design/brief.md`）。
3. scenario 结果（名称 + 通过/失败，`aiui live scenario --name <n> --json`）。
4. 明确的提问：「这些屏幕与交互是否通过？可以冻结批准版本吗？」

## 收集批准（live 默认路径）

1. 启动控制台（由用户/你启动，保持会话不关）：

```bash
aiui live --project <dir> --sim real
# 打印 live: http://127.0.0.1:<port>/  （MCP 里 aiui_design_request_approval 返回 console_url）
```

2. 用户在控制台里：逐屏查看真实帧 → 点选/编辑/跑 scenario → 录制 trace →
   **输入自己的批准语**（`通过` / `可以` / `OK` / `approved` / 「就按这个做」）→ 点 Approve。
   - 服务端要求：每屏 reviewed 截图、trace（`design/traces/*.json`）、覆盖率完整或
     显式 waiver、会话 nonce 未用/未超 TTL（默认 30 分钟，`--receipt-timeout` 可调）。
   - 控制台写 `design/approved/receipt.json`（`channel=live-console`），并记录
     `spec_sha256` / `ui_bin_sha256` / `build_sha256` / screens / coverage / trace /
     phrase / reviewer / session。
3. 用户说「先这样」「差不多」不算批准：追问「是否允许冻结为批准版本？」；不要替用户
   写批准语，不要用「已确认」当原话。
4. 拿到回执后，agent 执行**唯一**的冻结命令：

```bash
aiui design approve --project <dir> \
  --receipt design/approved/receipt.json --json
```

它会：
- 校验回执 schema、哈希链（标记 / `ui.bin` / `aiui_live_sim`）、reviewed 截图与
  shots index、trace 哈希、覆盖率/waiver、session nonce 与 TTL、ledger 单次使用；
- 再跑静态审计 + blocking 问题 + brief 非空；
- 冻结 `design/approved/{app.ui.xml, ui.bin, receipt.json}`；
- 写 `design/approved/approval.json`（`version:2`, `mode:"live"`, `receipt_sha256`,
  `spec_sha256`/`markup_sha256`, `ui_bin_sha256`, `build_sha256`, `coverage`,
  `screens`, `phrase`, `reviewer`, `channel`, `session`, `approved_by`, `confirmation`,
  `created_at`, `warnings`）；
- 把回执 nonce 记入 `.aiui/receipt_ledger.json`；`workflow.stage = approved`。

`--dry-run` 只检查不写（不消耗 nonce）。`--by` 可选，回执里的 `reviewer` 才是权威。

## 批准后的变更

任何标记/构建哈希变化 → 批准失效：

```bash
aiui design reopen --project <dir> --reason "用户要求改温度范围"
```

然后重新 `aiui live` → 人类 review → 新回执 → `design approve --receipt`。
不要偷偷沿用旧回执/旧 `design/approved/`。

## legacy HTML 项目（仅兼容）

旧项目（无 `design/*.ui.xml`、已有 `design/approved/approval.json`）保留旧的
HTML/spec/shot 哈希校验；`lint` / `design check` / `gen` / `extract` 会带 `GATE_LEGACY` 警告
（lint 里是 `L009`）。**不能新建 legacy 批准**：`design approve --confirmation`
不再接受。迁移路径：加 `design/app.ui.xml` → `aiui live` → 人类控制台批准 →
`design approve --receipt`。不要为了省事手改 `design/approved/`。

## 反模式

- ❌ 用户没看/没在控制台点 Approve 就说「已批准」。
- ❌ `aiui design approve --confirmation "<原话>"`（单独使用必失败）。
- ❌ 自己 `curl -X POST /api/approve` 或伪造/复制 `receipt.json`、伪造 trace/截图。
- ❌ 把 `--confirmation`/「我确认」当用户原话，或替用户写批准语。
- ❌ 手改 `design/approved/*`、`.aiui/receipt_ledger.json`、投影文件。
- ❌ 绕过回执门禁（例如手工复制 contract/ui.bin 到 `design/approved/`）。
