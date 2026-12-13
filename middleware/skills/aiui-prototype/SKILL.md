---
name: aiui-prototype
description: Author and iterate the fixed-format aiui HTML prototype (prototype.spec.json → prototype.html) with the design-time IO panel. Use when building/changing screens, widgets, bindings, rules, scenarios, shots, or when the user reviews the rendered prototype.
---

# aiui prototype：写 spec、构建、给用户看

固定格式 HTML 不是自由网页，而是 **LVGL 可表达子集** 的渲染器。规则：
**能在 spec 里表达的，LVGL 就能实现；表达不了的，校验器直接拒绝。** 不要手改
`prototype.html`，只改 `design/prototype.spec.json`。

## 循环

```bash
aiui design build --project <dir>        # 校验 + 内联资源 + 生成 HTML
aiui design serve --project <dir>        # 本地预览，改 spec 后自动刷新
aiui design shot --project <dir>         # 精确尺寸参考截图（CDP，等字体就绪）
aiui design check --project <dir> --render --json   # 全门禁 + scenario 自测
```

给用户看时：优先发 1–3 张 `design/shots/*.png`，并说明哪些是静态、哪些可交互；
让用户打开 `prototype.html` 或 `design serve` 的 URL 亲手点。

## spec 结构（顶层）

| 字段 | 说明 |
|---|---|
| `proto_version` | 必须是 1 |
| `meta` | `name/display{width,height,color_depth}/input/language/lvgl_target` |
| `theme` | `colors/fonts/radius/space`；节点只引用 token |
| `assets` | `{id,kind,path,origin,license}`；图片节点用 id 引用 |
| `subjects` | M→V 状态：`name/type/init/min/max/values/unit/storage/exposed` |
| `commands` | V→M 意图：`name/arg(none|int)/exposed` |
| `events` | V→M 事实：`name/arg/exposed` |
| `screens` | `id/root`；root 必须是 `obj`，abs 布局覆盖全屏 |
| `nav` | `{cmd, screen}`；命令触发切屏 |
| `rules` | `{on:{cmd|event}, do:[...]}`；原型与 presenter 同源 |
| `scenarios` | 可执行的验收步骤（see below） |
| `shots` | 要渲染/批准的屏幕状态 |
| `open_questions` | grill 的机器可读记录 |

## 节点

`type`：`obj label button image slider arc bar switch checkbox dropdown roller led line`。
容器只有 `obj` 和 `button`。每个节点必须有 `id`、`layout`。

- 绝对布局：`{"type":"abs","pos":[x,y],"size":[w,h]}`
- flex：`{"type":"flex","dir":"row|column","gap":8,"pad":16,"align_main":"start|center|space_between","align_cross":"start|center|stretch","size":[w,h]?}`
- 样式键（只能用这些）：`bg_color bg_opa text_color text_opa border_color border_width border_opa radius pad_all pad_x pad_y opa font text_align letter_space line_space shadow_width shadow_color shadow_opa`
- 颜色/圆角/间距/字体优先写 **theme token**；字面量会产生 `SP030` 警告。

## 绑定

```json
"bind": {"subject": "target_c", "prop": "text", "fmt": "%d°C"}
```

| 控件 | 可绑定 prop | 事件 |
|---|---|---|
| label | text, hidden, disabled | click |
| button | hidden, disabled | click, long_press |
| image | hidden, disabled | click |
| slider/arc/bar | value | value_changed |
| switch/checkbox | checked | checked |
| dropdown/roller | selected | value_changed |
| obj | hidden, disabled | click, long_press |

- 双向输入（滑杆/开关/下拉）在原型里**本地先更新 subject，再发事件**；M 侧应把事件当作事实。
- 数字→文字：`fmt` 必须含 `%d`/`%s`；枚举 subject 有 `values` 时可省略 fmt。
- 命中行/按钮的 click：`"events":[{"on":"click","cmd":"TEMP_UP"}]`。

## 规则与导航

```json
"rules": [
  {"on":{"cmd":"TEMP_UP"}, "do":[{"target":"target_c","op":"add","value":1}]},
  {"on":{"event":"TEMP_SENSOR"}, "do":[{"target":"target_c","op":"set","value_from":"arg"}]}
],
"nav": [{"cmd":"GO_SETTINGS","screen":"settings"}]
```

`op`: `set/add/toggle/clamp`；`value_from: arg|current`。`goto` 用 `{"goto":"settings"}`。
复杂业务不要塞进 rules；超出表能力时写 `rules_js`（只用于原型），并明确告知必须人工落到
`presenter.c`，同时用 scenario 兜底。

## scenarios（批准前必须能跑）

```json
{"name":"temp_buttons","steps":[
  {"cmd":"TEMP_UP"},
  {"expect":{"subject":"target_c","value":22}},
  {"set":"temp_slider","value":25},
  {"tap":"child_lock_switch"},
  {"expect":{"screen":"settings"}},
  {"expect":{"widget":"temp_value","text":"22°C"}}
]}
```

- `tap` 只对**当前屏**的控件有效；开关 tap 会切换，滑杆 `set` 会写 subject 并发事件。
- 运行：`aiui design check --render`，页面内也可用自带 IO 面板「Scenarios」。

## 固定运行时（不要改）

`middleware/generator/aiui/proto/{template.html,runtime.css,runtime.js}`：
- 字体通过 `FontFace(ArrayBuffer)` 注册，避免 data-URI 字体在无头 Chrome 里随机失败。
- `?shot=1&screen=…&set=k:v`：只出设备画布，精确 W×H。
- `?selftest=1`：跑所有 scenarios，把 JSON 写进 `#aiui-selftest`。
- `?panel=0`：隐藏 IO 面板。

## 常见错误

| code | 含义 | 修法 |
|---|---|---|
| `SP011` | 样式键/颜色 token 不存在 | 用 theme.colors 里的 token |
| `SP012` | 绑定 prop 不支持 / subject 不存在 | 查上表，先加 subject |
| `SP013` | 事件与控件类型不匹配 | 按钮用 click，滑杆用 value_changed |
| `SP019` | 用了保留名 | `SCREEN` / `SCREEN_READY` 由生成器追加 |
| `GATE001` | blocking 问题未答 | 回到 `aiui-grill` |

## 迭代纪律

- 一次只改一屏/一组交互；每次改完 build + shot + check。
- 视觉差异只改 spec（token/布局/字体），不写 C。
- 用户没批准前不要 `gen`；批准后改 spec 会让 approval 失效，必须重新批准。
