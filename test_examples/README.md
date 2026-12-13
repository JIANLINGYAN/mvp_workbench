# test_examples

这个目录放**可运行的示例与测试素材**，用来验证和打磨组件能力；它不是组件源码。

- `demo-2s/`：入库的回归样例，已批准/生成/验证，改动方式必须是「改 spec → 重新批准 → CLI 重生成」。
- `html/`：外部 HTML 测试素材（温控/混音器/手表），**不是**固定格式原型，用于后续 HTML 导入能力。

用户可以在本目录下继续添加自己的示例；需要长期回归的示例应一并提交，临时工程请放
`.aiui/vendor/` 之外的本地目录或自行忽略。

## demo-2s

480×480、2 屏（home / settings）的温控 demo。它覆盖：

- 固定格式 spec → 自包含 HTML（含设计期 IO 面板）；
- 6 个 scenario（温度按钮/传感器/滑杆/导航/设置控件/下限 clamp）；
- 3 张批准参考图（home_idle / home_warm / settings）；
- 用户批准 → contract/IR/panel/scenarios/reference + contract C 头；
- 至少一处「阻断问题 → 批准 → 改 spec → 批准失效」的回归测试（见
  `middleware/tests/python`）。

```
demo-2s/
  design/prototype.spec.json    设计源
  design/prototype.html         构建产物（不要手改）
  design/brief.md               grill 记录
  design/shots/                 参考截图
  design/approved/              冻结的批准产物 + approval.json
  contract/ ui/ panel/ app/ ... 投影（不要手改）
  reference/                    投影参考图
  .aiui/workflow.json           当前 stage = verified
```

常用命令（在 `demo-2s/` 内）：

```bash
../../middleware/bin/aiui status --project . --json
../../middleware/bin/aiui design check --project . --json
../../middleware/bin/aiui gen --project . --check --json
../../middleware/bin/aiui lint --project . --json
```

字体为 Noto Sans（OFL-1.1），图标由脚本生成（CC0），许可证见
`demo-2s/design/assets/fonts/` 与 `middleware/docs/THIRD_PARTY.md`。

**不要**为了改页面去手改 `design/approved/` 或投影文件；改
`design/prototype.spec.json`，重新 build → shot → 让用户批准 → gen。
