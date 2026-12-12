# Fixtures

这些是**入库的验收样例**，不是用户临时工程（临时工程仍放 `examples/`，不入库）。

## demo-2s

480×480、2 屏（home / settings）的温控 demo。它覆盖：

- 固定格式 spec → 自包含 HTML（含设计期 IO 面板）；
- 6 个 scenario（温度按钮/传感器/滑杆/导航/设置控件/下限 clamp）；
- 3 张批准参考图（home_idle / home_warm / settings）；
- 用户批准 → contract/IR/panel/scenarios/reference + contract C 头；
- 至少一处「阻断问题 → 批准 → 改 spec → 批准失效」的回归测试（见 `tests/generator`）。

```
demo-2s/
  design/prototype.spec.json    设计源
  design/prototype.html         构建产物（不要手改）
  design/brief.md               grill 记录
  design/shots/                 参考截图
  design/approved/              冻结的批准产物 + approval.json
  contract/ ui/ panel/ app/ ... 投影（不要手改）
  reference/                    投影参考图
  .aiui/workflow.json           当前 stage = extracted
```

常用命令：

```bash
../../bin/aiui status --project . --json
../../bin/aiui design check --project . --render --json
../../bin/aiui gen --project . --check --json
../../bin/aiui lint --project . --json
```

字体为 Noto Sans（OFL-1.1），图标由脚本生成（CC0），许可证见
`demo-2s/design/assets/fonts/` 与 `docs/THIRD_PARTY.md`。

**不要**为了改页面去手改 `design/approved/` 或投影文件；改
`design/prototype.spec.json`，重新 build → shot → 让用户批准 → gen。

> 外部 HTML（例如根目录的 `html/`）不是 fixture，也不是固定格式原型；它是后续
> 「外部 HTML 输入」的测试素材。
