---
name: aiui-workflow
description: Drive the aiui design-first workflow (intake → grill → prototype → approve → gen → verify). Use when a project uses the aiui component, when a user provides reference images/HTML/Figma/LVGL code and asks for an MVP LVGL UI, or when resuming an aiui project.
---

# aiui 工作流总控

你的职责是让用户**先满意原型，再生成代码**。不要跳阶段，不要替用户批准。

## 阶段机

```
intake → grill → prototype → review → approved → extracted → generated → verified → ported
```

- `intake`：`aiui design ingest <inputs...>` 收编图片/HTML/LVGL C/笔记。
- `grill`：用 `aiui-grill` 追问，写 `design/brief.md`，把 `open_questions` 的状态改成 `answered`。
- `prototype`：改 `design/prototype.spec.json`，`aiui design build`，`aiui design serve` 给用户看。
- `review`：`aiui design shot` + `aiui design check --json   # 已批准 fixture 不重渲染；改设计后再 --render`，把 `design/shots/*.png` 给用户看。
- `approved`：只有用户明确说「通过/可以/OK/approved」后，才能 `aiui design approve`。
- `extracted`：`aiui gen` 把批准产物投影成 contract/IR/panel/scenarios/参考图 + contract C 头。
- `generated`：`aiui gen` 已写出 C/sim/tests；`aiui build` + `aiui test`。
- `verified`：`aiui verify` 全绿（像素热力图/结构 F1/性能/泄漏）。
- `accepted`：人类在 `review` 里 Accept；`aiui acceptance status` 同步。
- `ported`：设备接入（后续）。

## 生成后必跑

```bash
aiui build --project <dir> --json
aiui test  --project <dir> --json
aiui verify --project <dir> --json
aiui acceptance package --project <dir> --json
acceptance/<dir>/run.sh             # 人类验收（不是 aiui panel）
```

失败时读 `.aiui/reports/verify-*/report.json` 的 `failures` / `next_actions`；
像素/结构问题回 `design` 改 spec 并重批，不要手改生成 C。

## 每次开始先跑

```bash
aiui status --project <dir> --json
```

读 `stage`、`gates`、`open_questions`、`next_actions`。只做 `next_actions` 里的下一步；
如果用户要求跳步，解释门禁并给出最低成本的合规路径。

## 门禁（不可绕过）

- `aiui gen` 要求 `design/approved/prototype.{html,spec.json}` 与 `approval.json` 哈希一致；
  spec 改了但没重批 → 失败（`GATE_STALE`）。
- `design approve` 要求：spec 0 error、shots 全渲染、scenarios 全过、brief 非空、
  无 blocking 未答问题、用户原话。
- 生成文件（contract/IR/panel/scenarios/reference）禁止手改；`aiui lint` 会检出。
- 视觉/行为改动 → 回 design 重新批准；只修生成器 bug 才允许直接改生成器。

## 工作目录

```
design/prototype.spec.json   设计源（可改）
design/prototype.html        构建产物（固定运行时，不手改）
design/shots/                参考截图
design/approved/             冻结的设计真源 + approval.json
contract/ ui/ panel/ reference/ tests/scenarios/gen/  ← 投影，不手改
.aiui/workflow.json          阶段与门禁，CLI/MCP 共用
```

## 交互规则

- 用户没批准前，不要 `gen`，不要写 C，不要声称「已经完成」。
- 用户批准后改了 spec：明确告知「批准已失效」，重走 review/approve。
- 用 `--json` 读命令结果；失败读 `error.code` 与 `error.hint`。
- 每次给用户看 1–3 张关键截图 + 一段「已实现/未实现」清单，再问是否通过。

## 与其他 skill 的关系

- 缺信息 → `aiui-grill`
- 写/改 spec、build/serve/shot → `aiui-prototype`
- 用户验收 → `aiui-approve`
- 输入导入 → `aiui-import`
- 投影/生成/检查 → `aiui-codegen`
