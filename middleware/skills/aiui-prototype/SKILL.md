---
name: aiui-prototype
description: Author and iterate the aiui live UI in declaration-first UI-MARKUP (design/app.ui.xml or design/draft.ui.xml) with aiui live / click-to-inspect / structured edits. Legacy fixed-format HTML prototype (prototype.spec.json -> prototype.html) is compatibility only.
---

# aiui prototype：写 UI-MARKUP，在真实 LVGL 里看效果

**默认路径是 live 标记**：`design/app.ui.xml`（AIUI-UI-MARKUP v1）→ A/B 编译 → `ui.bin`
→ C loader → 真实 LVGL 控件树。**不是网页**：不写 HTML/CSS/JS、不写 `rules_js`、不写
自由 C；只使用 9.5.0 策展子集（`middleware/generator/aiui/lvgl95_vocab.json`）。
固定格式 HTML（`prototype.spec.json` → `prototype.html`）是 **legacy 兼容/迁移路径**，
仅用于已有 HTML 项目与冻结的 `demo-2s` 样例；新设计不要从 HTML 开始。

## live 循环

```bash
# 从 evidence 生成第一版草稿（可选；library API）
#   python3 -c 'from aiui.paths import Project; from aiui import ui_draft; ...'
#   -> design/draft.ui.xml（DRAFT001–DRAFT007 为草稿级诊断，见 UI-MARKUP §6）
# 人工/Agent 把草稿审成 design/app.ui.xml，只改标记

aiui live --project <dir> --sim real     # 启动真实 LVGL 会话 + 控制台 URL
aiui live status    --url <url> --json   # 会话/哈希/reload/sim
aiui live shot      --name home_idle --screen home --json    # 真实帧 -> design/shots/
aiui live scenario  --name temp_buttons --json               # 跑场景
aiui live inspect   --x 138 --y 101 --json                   # 点选控件 -> 源码 file:line:column
aiui live apply     --ops '[{"op":"set-attr","node":"btn_plus","name":"text","value":"Add"}]' --json
```

- 编辑只走 `design/*.ui.xml`（或 `live apply` 的结构化 ops）；`ui.bin`/C/IR/截图都是产物。
- `live apply` 支持 `set-attr` / `remove-attr` / `set-style` / `set-bind` / `set-event` /
  `set-token` / `add-node` / `remove-node` / `move-node`；**原子**：整批校验失败则标记
  不变（`LIVE_COMPILE` 带 `UIxxx` 行列诊断；未知 token/目标为 `LIVE_BAD_REQUEST`）。
- 属性/样式/颜色 token 改动热重载（`aiui_ui_reload`，保留 subject 与当前屏，目标
  <100 ms）；契约/schema、rules/nav、主题字体等会重建沙盒 C 并重启 sim（状态回放）。
- 改完用 `aiui live shot` 给用户看真实 LVGL 帧；1–3 张关键屏 + 「已实现/未实现」清单。

## 标记结构（摘要，规范见 `middleware/docs/UI-MARKUP.md`）

```xml
<ui version="1" lvgl="9.5.0" name="app" width="480" height="480"
    color-depth="16" input="touch" language="en">
  <theme>
    <color name="bg" value="#0f1418"/>
    <font name="body" builtin="Montserrat" size="16" weight="400"/>
    <radius name="card" value="12"/><space name="md" value="12"/>
  </theme>
  <subjects>
    <subject name="target_c" type="int" init="21" min="10" max="30" unit="°C"/>
  </subjects>
  <commands><command name="TEMP_UP"/></commands>
  <events><event name="TEMP_SET" arg="int"/></events>
  <screens>
    <screen id="home">
      <col pad="md" gap="md" size="480 480">
        <label id="temp_value" bind="target_c" prop="text" fmt="%d°C" font="body"/>
        <button id="btn_plus" text="+" cmd="TEMP_UP"/>
      </col>
    </screen>
  </screens>
  <rules>
    <rule on="cmd:TEMP_UP"><set target="target_c" op="add" value="1"/></rule>
  </rules>
  <nav><go cmd="GO_SETTINGS" screen="settings"/></nav>
  <scenarios>
    <scenario name="temp_buttons"><cmd name="TEMP_UP"/><expect subject="target_c" value="22"/></scenario>
  </scenarios>
  <shots><shot name="home_idle" screen="home"/></shots>
</ui>
```

- 根必须 `version="1" lvgl="9.5.0"`；控件：`label button image slider arc bar switch
  checkbox dropdown roller led line`；容器：`col row abs obj`。
- 绑定 `bind`/`prop`/`fmt`；事件 `cmd`/`event`/`on`；`rules` 只有 `set/add/toggle/clamp`；
  复杂逻辑写 `app/src/user_*.c` 并用 scenario/trace 兜底，不要写脚本/`rules_js`。
- 主题只用 token（字面量 `UI030` 警告）；ID 稳定（trace/截图/测试按 ID 引用）。
- 草稿 `design/draft.ui.xml` 不是最终真源：审阅后落成 `design/app.ui.xml`；`DRAFTxxx`
  是草稿诊断（`DRAFT001` 缺 evidence、`DRAFT004` 不支持的输入、`DRAFT005` 缺失输入
  文件、`DRAFT006` 导入器失败等），不阻断产出可编译草稿。

## 常见错误

| code | 含义 | 修法 |
|---|---|---|
| `UI001`–`UI012` | 标记语法/引用/能力/版本/属性/重复组件 | 按 `diagnostics` 的 file:line:col 修；见 UI-MARKUP §8 |
| `UI030` | 字面样式绕过 token | 改成 theme token |
| `L020`–`L027` | 审计：未覆盖控件/未绑定 subject/命令或事件无生产者/消费者/占位文本/`rules_js` | 补 scenario、绑定/事件、真实文案；`rules_js` 删除 |
| `LIVE_COMPILE` | 编辑不编译 | 标记回滚，按 diagnostics 修 |
| `GATE_RECEIPT` | 没有合法人类回执 | 让人类在 live 控制台批准；不要 `--confirmation` 自批 |

## legacy HTML 原型（仅兼容）

仅当项目已有 `design/prototype.spec.json` / `prototype.html` 或 `demo-2s` 回归时使用：
`aiui design build/serve/shot/preview/check --render`。规则与错误码见
`PROTO-SPEC.md`（`SPxxx`、`GATE001`）。**不要在新项目里写 `prototype.spec.json`、
`rules_js` 或手改 `prototype.html`**；新设计走 `design/app.ui.xml`。

## 迭代纪律

- 一次只改一屏/一组交互；每次改完 `aiui live shot` + `live scenario`。
- 视觉差异只改标记（token/布局/字体）；不写 C/HTML/JS/CSS。
- 用户没批准前不要 `gen`/`extract`；批准后改标记会让回执失效，必须重走 live review。
- 先跑 scenario 再手动交互：live 场景从当前状态执行（见 `LIVE-API.md` 已知限制）。
