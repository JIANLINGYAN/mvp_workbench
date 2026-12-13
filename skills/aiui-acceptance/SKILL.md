---
name: aiui-acceptance
description: Build the human acceptance package (native single-window review app + human report) after aiui verify is green, and read the human Accept/Reject decision. Use for the second human touchpoint, after implementation and before device porting.
---

# aiui acceptance：人类最终验收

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
- 不要把“verify 绿”说成“人类已验收”；必须读 `acceptance.json`。
- 当前是 simulator acceptance，不是真机。

## 失败处理

- 打不开：看 `README.txt`、`lib/`、`run.sh` 的 LD_LIBRARY_PATH。
- 面板/设备点不动：先跑 `review --selftest`；再跑原生 `test_input`；检查是否旧二进制。
- 人类拒绝：记录 note，回 design/generator 修，重新 verify/package。
