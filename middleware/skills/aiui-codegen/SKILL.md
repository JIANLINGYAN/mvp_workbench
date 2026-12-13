---
name: aiui-codegen
description: Project an approved aiui prototype into contract/IR/panel/scenarios/reference and run generation/lint/verify. Use after the user approves the HTML, when checking projection drift, or when preparing the C build milestone.
---

# aiui codegen：批准什么，就生成什么

## 前提

- `design/approved/approval.json` 存在且哈希一致；
- 工作副本 spec 与批准 spec 一致（改过就要重批）；
- `aiui design check --render` 全绿。

## 生成

```bash
aiui gen --project <dir> --json
```

产物（全部为确定性投影，禁止手改）：

| 文件 | 内容 |
|---|---|
| `contract/contract.json` | subjects/commands/events + `screen_count` + 保留 `SCREEN`/`SCREEN_READY` |
| `contract/gen/contract_gen.{h,c}` | C 枚举、schema 表、名字查找、`AIUI_SUBJ_SCREEN` |
| `ui/ui.ir.json` | 屏幕/节点/主题/绑定/导航，生成器输入 |
| `panel/panel.json` | PC IO 面板的控制面清单 |
| `app/presenter.plan.json` | rules + nav，presenter 种子 |
| `tests/scenarios/gen/*.jsonl` | 原型 scenarios 投影成场景 |
| `reference/*.png` | 批准原型的精确渲染 |

`aiui gen --check` 只校验投影是否是批准的确定性结果；`aiui lint` 查手改、manifest 漂移、
`app/` 引入 LVGL、`ui/` 发布状态等架构违规。

## 生成后

`aiui gen` 会写：

- contract/IR/panel/presenter plan/scenarios/reference + `contract/gen/aiui/`；
- C 工程：`ui/`、`app/`、`sim/`、`tests/`；
- `budget.json` 与 `.aiui/manifest.json`；stage 变为 `generated`。

```bash
aiui build --project <dir> --clean --json
aiui test  --project <dir> --json
aiui verify --project <dir> --json
aiui acceptance package --project <dir> --json
```

增量更新先用 `aiui gen --plan` 看 added/changed/conflicts；手改生成文件默认拒绝，
用 `--force/--adopt/--new` 明确处理。详见 `../../docs/INCREMENTAL.md`。

`verify` 的顺序：lint → gen 一致性 → build → C 测试 → 逐屏截图/像素/热力图 →
结构 F1 → 200 次切屏泄漏 → heap/帧耗时预算 → HTML 报告。
失败时：视觉/结构问题回 design 改 spec 重批；生成器 bug 修 generator。

在没有 `build` 实现的当前版本，不要运行不存在的命令；用 `aiui status` 的 `next_actions`
作为唯一真相。

## 投影变更纪律

- 想改契约/IR/绑定 → 改 `prototype.spec.json`，重新 build + approve + gen。
- 投影文件出现的 diff 视为异常：`aiui lint` 会报 `L002/L005`。
- 生成器 bug → 修 `middleware/generator/`，不要改生成物。
- 新增 subject/command/event → 必须在 spec 中声明并重新批准。
