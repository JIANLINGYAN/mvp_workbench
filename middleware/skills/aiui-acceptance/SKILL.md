---
name: aiui-acceptance
description: Build the human acceptance package (native single-window review app + human report) after aiui verify is green, and read the human Accept/Reject decision. Use for the second human touchpoint on generated-C (legacy HTML) projects, after implementation and before device porting. Live markup projects stop at receipt approval + projections in this milestone.
---

# aiui acceptance：人类最终验收（第二个参与点）

aiui 有两个人类参与点：

1. **设计批准（live 默认路径）**：人类在 `aiui live` 控制台 review 真实 LVGL 帧、点
   Approve，写 `design/approved/receipt.json`；agent 只执行
   `aiui design approve --receipt design/approved/receipt.json` 冻结。**不能自批、
   不能 `--confirmation` 单独批准。** 详见 `aiui-approve` 与 `LIVE-API.md` §4。
2. **最终验收（本 skill）**：`aiui acceptance package` 生成 `acceptance/<project>/` 的原生
   `review` 程序；人类点 Accept/Reject 写 `acceptance.json`。

> 范围：`acceptance package` 依赖 `aiui verify` 绿、生成 C 工程，因此当前只适用于
> **legacy HTML 生成 C 路径**（如 `test_examples/demo-2s`）。live 标记路径在本里程碑
> 没有固件 C codegen/verify（`firmware codegen pending`），所以 live 项目的人类验收
> 目前止于 live 控制台回执 + 投影；不要为 live 项目伪造 `verify`/验收包。

## AI 侧

```bash
aiui verify --project <dir> --json
aiui acceptance package --project <dir> --json
```

- `package` 要求 `verify.ok=true`；生成 `acceptance/<project>/`：
  `review`、`run.sh`、`report.html`、`report.json`、`acceptance.json`、`package.json`。
- 人类只运行 `run.sh`，不需要 Python/浏览器。
- `review` 左侧设备、右侧按 `panel.json` 交互描述生成的面板；鼠标=单指触摸。
- 人类点 Accept/Reject 写包内 `acceptance.json`。

## 读回

```bash
aiui acceptance status --project <dir> --json
```

- accept → stage `accepted`；reject → 回到 `verified`，note 保留。
- 不要把“verify 绿”或“回执已冻结”说成“人类已验收”；必须读 `acceptance.json`。
- 当前是 simulator acceptance，不是真机。

## 失败处理

- 打不开：看 `README.txt`、`lib/`、`run.sh` 的 LD_LIBRARY_PATH。
- 面板/设备点不动：先跑 `review --selftest`；再跑原生 `test_input`；检查是否旧二进制。
- 人类拒绝：记录 note，回 design/generator 修（live 标记改动要重走 `aiui live` 回执），
  重新 verify/package。
- legacy 项目被 `lint`/`check` 带 `GATE_LEGACY` 警告是预期；新项目请迁移 live。
