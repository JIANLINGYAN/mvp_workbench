---
name: aiui-approve
description: Present the aiui prototype for explicit user approval, collect the user's own approval words, and run aiui design approve (or reopen). Use only when the prototype has been rendered and the user is reviewing it.
---

# aiui approve：用户点头之前，不进入代码生成

## 前置

先确认：

```bash
aiui design check --project <dir> --render --json
```

需要 `gates.spec_valid / shots / scenarios = true`，`brief` 非空，
`open_questions.blocking = 0`。若失败，回到 `aiui-prototype` / `aiui-grill`，不要催批准。

## 给用户看的材料

1. 每屏一张 `design/shots/*.png`（或 `aiui design preview`）。
2. 一段「已实现 / 未实现 / 假设」清单（从 `brief.md` 的假设台账来）。
3. 交互验证结果：scenario 名称 + 通过/失败；失败要贴 `report.json` 的 `next_actions`。
4. 明确的提问：「这些屏幕与交互是否通过？可以生成 MVP 代码吗？」

## 收集批准

- 必须拿到用户**自己的话**：`通过` / `可以` / `OK` / `approved` / 「就按这个做」。
- 用户说「先这样」「差不多」不算批准：追问「是否允许冻结为批准版本并生成代码？」。
- 不要替用户写批准语；不要用「已确认」当原话。

## 执行

```bash
aiui design approve --project <dir> \
  --by "<你的名字/agent>" \
  --confirmation "<用户原话>" --json
```

它会：
- 重新渲染 shots + 跑 scenarios；
- 冻结 `design/approved/prototype.{html,spec.json}`；
- 写 `design/approved/approval.json`（spec/html/每张 shot 的 sha256 + 原话 + 时间）；
- `workflow.stage = approved`。

`--dry-run` 只检查不写；`--no-render` 仅用于调试，正常批准不要用。

## 批准后的变更

任何 spec 修改 / 重新 build 改变哈希 → 批准自动失效：

```bash
aiui design reopen --project <dir> --reason "用户要求改温度范围"
```

然后重新走 `prototype → review → approve`。不要偷偷沿用旧 approval。

## 反模式

- ❌ 用户没看就说「已批准」。
- ❌ 用「我确认」代替用户原话。
- ❌ 批准后直接手改 `design/approved/` 或投影文件。
- ❌ 绕过 `gen` 的门禁（例如手工复制 contract）。
