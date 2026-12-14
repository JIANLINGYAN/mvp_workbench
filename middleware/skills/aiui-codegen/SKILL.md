---
name: aiui-codegen
description: Project an approved aiui live design (UI-MARKUP + human receipt) into contract/IR/ui.bin with extract/gen, and run lint/gen --check; legacy HTML projects still project to contract/IR/panel/scenarios/C. Use after the human receipt is frozen, when checking projection drift, or when preparing the C build.
---

# aiui codegen：批准什么，就投影什么

## 前提

- live 项目：`design/approved/{app.ui.xml, ui.bin, receipt.json}` + `approval.json`
  （`mode:"live"`）存在且哈希一致；工作标记与 `receipt.spec_sha256` 一致（改过就要重走
  live review/回执）；`aiui design check --json` 绿。
- legacy HTML 项目：`design/approved/{prototype.html, prototype.spec.json, approval.json}`
  哈希一致；`lint`/`check` 会带 `GATE_LEGACY` 警告（`L009`），仅作兼容。

## live 路径（默认）

```bash
aiui extract --project <dir> --json       # contract + ui/ui.ir.json + ui/ui.bin
aiui lint    --project <dir> --json       # 回执/投影/审计 L001–L012, L020–L027
aiui gen     --project <dir> --check --json   # 投影必须等于批准标记的确定性结果
aiui gen     --project <dir> --json       # 幂等打包（firmware C codegen pending）
```

产物（确定性投影，禁止手改）：

| 文件 | 内容 |
|---|---|
| `contract/contract.json` | subjects/commands/events + `screen_count` + 保留 `SCREEN`/`SCREEN_READY` |
| `ui/ui.ir.json` | 规范 IR（屏幕/节点/主题/绑定/导航/规则） |
| `ui/ui.bin` | 运行时 UI 二进制（与 `receipt.ui_bin_sha256` 一致） |

- `extract` 先校验回执 + 静态审计（`GATE_AUDIT`）；失败给出 `issues`。
- `gen --check` 不写文件，只比较 `contract`/`ir`/`ui_bin` 哈希；不一致退出 1（`L002`）。
- `gen` 在 live 路径幂等：已是最新则 `up_to_date=true`；`next` 为
  `firmware codegen pending`——**当前里程碑不生成固件 C**，live 路径止于回执 + 投影。
- 不要手改 `ui.bin`/IR/contract；`lint` 会报 `L001`/`L002`/`L005`。`gen --force` 只
  重建投影，不能伪造批准。

## legacy HTML 生成 C（兼容路径）

```bash
aiui gen --project <dir> --json          # 投影 + contract_gen C + ui/ app/ sim/ tests/
aiui build --project <dir> --clean --json
aiui test  --project <dir> --json
aiui verify --project <dir> --json
aiui acceptance package --project <dir> --json
```

产物：`contract/`、`ui/`、`app/`、`sim/`、`tests/`、`panel/`、`reference/`、`budget.json`、
`.aiui/manifest.json`。`verify` 顺序：lint → gen 一致性 → build → C 测试 → 逐屏截图/
像素/热力图 → 结构 F1 → 200 次切屏泄漏 → heap/帧耗时预算 → HTML 报告。

`aiui gen --check` 只校验投影是批准的确定性结果；`aiui lint` 查手改、manifest 漂移、
`app/` 引入 LVGL（`L006`）、`ui/` 发布状态（`L007`）、批准 HTML 哈希（`L008`）等。
`GATE_LEGACY` 是预期警告，不是失败；但它意味着缺回执/覆盖率/构建证明，新工作不要
继续留在该路径。

## 审计与门禁码（live）

| code | 含义 | 处理 |
|---|---|---|
| `GATE_APPROVED` / `GATE_STALE` / `GATE_CORRUPT` | 未批准/审批过期/文件损坏 | 重走 live review → 回执 → `design approve --receipt` |
| `GATE_RECEIPT` | 回执缺失/字段/哈希链/session 不符 | 让人类重新在控制台批准；不要伪造或手改 |
| `GATE_ARTIFACT_FORGED` | 占位/伪造/调包的构建/截图/回执 | 重新构建并批准 |
| `GATE_SHOTS` | 截图缺失/变更 | 重新 `live shot` 并批准 |
| `GATE_AUDIT` | 静态审计错误（L020–L027） | 修标记/补 scenario；只有覆盖率可用人类 waiver |
| `GATE_LEGACY` / `L009` | legacy HTML 批准 | 计划迁移到 live；不要新建 legacy 批准 |

## 投影变更纪律

- 想改契约/IR/绑定/规则 → 改 `design/app.ui.xml`，重走 live review + 回执 + approve，
  再 `extract`/`gen`。
- 投影/生成物出现的 diff 视为异常：`aiui lint` 会报 `L002/L005`。
- 生成器 bug → 修 `middleware/generator/`，不要改生成物。
- 新增 subject/command/event → 在标记中声明并重新批准；审计要求每个交互控件/命令/
  事件有 producer/consumer 并被 scenario 或 trace 覆盖。
- 增量更新先用 `aiui gen --plan`；手改生成文件默认拒绝（`--force/--adopt/--new`），
  详见 `../../docs/INCREMENTAL.md`。
