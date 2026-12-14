# AIUI-UI-MARKUP v1 — 声明式 UI 标记规范

> 状态：P0 契约（LVGL **9.5.0** 锚定）。
> 机器可读词汇表：`middleware/generator/aiui/lvgl95_vocab.json`（由
> `middleware/tooling/scripts/gen_lvgl_vocab.py` 从本地 9.5.0 源码生成）。
> 本规范只暴露该词汇表的一个**策展子集**；标记不是 LVGL Pro 的 XML 规范，
> 也不是 HTML/CSS/JS。

## 1. 它是什么

`design/*.ui.xml` 是 AI 和人都可编辑的**声明式 UI 数据**；Python 编译器把它变成
规范 IR（当前为 `prototype.spec.json` v1，后续为 `ui.bin`），再由 C runtime loader
在桌面 SDL 里构建**真实 LVGL 控件树**。

- **不是**网页：没有 CSS、没有 JS、没有 DOM 语义。
- **不是**自由 C：每个标签/属性都必须能落到 LVGL 9.5.0 的真实 API（见 §9）。
- **唯一真源**：人只改标记；`.html`/`.bin`/`.c` 都是产物。

## 2. 文件

```
design/
  app.ui.xml            主文件（meta/theme/assets/contract/screens/rules/nav/scenarios）
  ui/<screen>.ui.xml    可选：单屏文件，由 <include file="..."/> 引入（P1）
  assets/               图片/字体
  brief.md              需求与假设台账
```

一个工程至少一个 `<ui>` 根元素。推荐每屏一个文件以缩小编辑面、便于并行。

## 3. 最小示例

```xml
<ui version="1" lvgl="9.5.0" name="aura-mini"
    width="480" height="480" color-depth="16" input="touch" language="en">

  <theme>
    <color name="bg"      value="#0f1418"/>
    <color name="text"    value="#f4f1ea"/>
    <color name="accent"  value="#ffb347"/>
    <font  name="h1"      file="assets/fonts/NotoSans.woff" size="40" weight="700"/>
    <radius name="card"   value="16"/>
    <space  name="md"     value="16"/>
  </theme>

  <subjects>
    <subject name="target_c" type="int" init="21" min="10" max="30" unit="°C"/>
  </subjects>
  <commands>
    <command name="TEMP_UP"/>
  </commands>
  <events>
    <event name="TEMP_SET" arg="int"/>
  </events>

  <screens>
    <screen id="home">
      <col pad="md" gap="md" size="480 480">
        <label id="temp_value" bind="target_c" prop="text" fmt="%d°C" font="h1" text-color="text"/>
        <row gap="md">
          <button id="btn_minus" text="−" cmd="TEMP_DOWN"/>
          <slider id="temp_slider" bind="target_c" prop="value" event="TEMP_SET"/>
          <button id="btn_plus"  text="+" cmd="TEMP_UP"/>
        </row>
        <button id="btn_settings" text="Settings" cmd="GO_SETTINGS"/>
      </col>
    </screen>
  </screens>

  <rules>
    <rule on="cmd:TEMP_UP">
      <set target="target_c" op="add" value="1"/>
    </rule>
    <rule on="event:TEMP_SET">
      <set target="target_c" op="set" value-from="arg"/>
    </rule>
  </rules>

  <nav>
    <go cmd="GO_SETTINGS" screen="settings"/>
  </nav>

  <scenarios>
    <scenario name="temp_buttons">
      <cmd name="TEMP_UP"/>
      <expect subject="target_c" value="22"/>
      <expect widget="temp_value" text="22°C"/>
    </scenario>
  </scenarios>

  <shots>
    <shot name="home_idle" screen="home"/>
  </shots>
</ui>
```

## 4. 元素与属性

### 4.1 根 `<ui>`

| 属性 | 必填 | 说明 |
|---|---|---|
| `version` | 是 | 标记版本，当前 `1` |
| `lvgl` | 是 | 必须 `9.5.0`（与清单/编译期闸门一致） |
| `name` | 是 | 工程名 |
| `width` / `height` | 是 | 逻辑分辨率 |
| `color-depth` | 是 | `16` / `24` / `32` |
| `input` | 是 | `touch`（MVP 只支持单指 tap） |
| `language` | 否 | BCP-47，默认 `en` |

### 4.2 `<theme>`

- `<color name value>`：颜色 token，值 `#RRGGBB` / `#RRGGBBAA`。
- `<font name file size weight>`：字体 token；`file` 相对 `design/`，或 `builtin="Montserrat"`。
- `<radius name value>`、`<space name value>`：数值 token。
- 节点只能引用 token；字面量产生 `UI030` 警告（与 IR 的 SP030 对齐）。

### 4.3 `<assets>`

```xml
<assets>
  <image id="sun" path="assets/sun.png" origin="generated" license="CC0-1.0"/>
</assets>
```

`kind` 由元素名决定（`image`/`icon`/`font`）；`path` 相对 `design/`。

### 4.4 契约元素

```xml
<subjects>
  <subject name="brightness" type="int" init="70" min="0" max="100" unit="%" storage="ram" exposed="true"/>
  <subject name="child_lock" type="bool" init="false"/>
  <subject name="status" type="string" init="" max-len="64"/>
</subjects>
<commands>
  <command name="GO_HOME" exposed="true"/>
  <command name="SEEK" arg="int"/>
</commands>
<events>
  <event name="BRIGHTNESS_SET" arg="int" exposed="true"/>
</events>
```

- 命名 `[A-Za-z][A-Za-z0-9_]*`；三类全局不重名。
- 保留名：subject `SCREEN`、event `SCREEN_READY`（生成器追加，标记里禁止声明）。
- `type`: `int` / `bool` / `string`；`init`/`min`/`max`/`values`/`max-len` 与 IR 一致。

### 4.5 屏幕与根节点

- 每个 `<screen>` 必须有且只有一个直接子元素（通常是 `<col>`/`<row>`/`<abs>`）。
- 编译器自动包一层 **abs `obj` 根**（覆盖整个 display、无 padding），以满足规范 IR
  中 `screen.root` 必须是 `obj` + 绝对布局的约束；标记里不需要手写这层。
- 多个直接子元素是 `UI009`（P1 再考虑多根/层叠）。

### 4.6 布局容器

| 标签 | 说明 |
|---|---|
| `<col>` | flex 纵向容器 |
| `<row>` | flex 横向容器 |
| `<abs>` | 绝对布局容器：`x y w h` |
| `<obj>` | 通用容器（未指定布局时报错） |

通用属性：

| 属性 | 说明 |
|---|---|
| `id` | 稳定 ID，`[a-z][a-z0-9_]*`，全工程唯一 |
| `flex` | `row` / `column`（与标签二选一，`<col>`/`<row>` 已隐含） |
| `gap` | flex 主/交叉间距（映射 `pad-row`/`pad-column`） |
| `pad` / `pad-x` / `pad-y` | 内边距 |
| `align-main` | `start center end space-between space-around space-evenly` |
| `align-cross` | `start center end stretch`（MVP 中 `stretch` 暂按 `start` 处理，与现有 codegen 一致） |
| `size` | `"宽 高"`；flex 容器可省略 |
| `x y w h` | 仅 `<abs>`/绝对节点 |
| `style` | 复用 `<styles>` 里的命名样式（P1） |
| 样式属性 | 见 §4.7 |

### 4.7 控件

| 标签 | 对应 IR type | 专有属性 | 可绑定 prop | 事件 |
|---|---|---|---|---|
| `<label>` | label | `text` | text | click |
| `<button>` | button | `text` | — | click / long-press |
| `<image>` | image | `src`（asset id） | — | click |
| `<slider>` / `<arc>` / `<bar>` | 同名 | `min` `max` `value` | value | value-changed |
| `<switch>` / `<checkbox>` | 同名 | `checked`；checkbox 额外 `text` | checked | checked |
| `<dropdown>` / `<roller>` | 同名 | `options="A,B,C"` `selected` | selected | value-changed |
| `<led>` | led | `color`（token） | — | — |
| `<line>` | line | `points="x,y x,y ..."` | — | — |

容器只有 `<obj>` / `<col>` / `<row>` / `<abs>` 和 `<button>`。

### 4.8 样式属性

只能使用以下键（映射到物理 LVGL style prop，见 `ui_vocab.SPEC_STYLE_PROPS`）：

`bg` `bg-opacity` `text-color` `text-opacity` `border-color` `border-width`
`border-opacity` `radius` `pad` `pad-x` `pad-y` `opacity` `font`
`text-align` `letter-space` `line-space` `shadow-width` `shadow-color` `shadow-opacity`

- 颜色/字体/圆角/间距优先引用 theme token；字面量警告。
- 不透明度 `0..255`；`font` 必须引用 `<theme><font>`。

### 4.9 绑定

```xml
<label bind="target_c" prop="text" fmt="%d°C"/>
<slider bind="target_c" prop="value" event="TEMP_SET"/>
```

- `bind` = subject 名；`prop` 见控件表；`fmt` 用于数字→文字，必须含 `%d`/`%s`。
- 双向输入（slider/arc/bar/switch/checkbox/dropdown/roller）在 UI 侧先写 subject 再发事件；
  M 侧把事件当事实。

### 4.10 事件

```xml
<button cmd="TEMP_UP"/>
<button event="SOME_EVENT"/>
<button cmd="TEMP_UP" on="long-press"/>
<slider event="TEMP_SET" on="value-changed"/>
<switch event="CHILD_LOCK_CHANGED" on="checked"/>
```

- `on` 默认按控件能力：button/label/image → `click`，slider/arc/bar/dropdown/roller → `value-changed`，
  switch/checkbox → `checked`。
- `cmd` 映射到 `command`，`event` 映射到 `event`；同一节点可多个事件子元素（P1）。

### 4.11 rules / nav

```xml
<rules>
  <rule on="cmd:TEMP_UP">
    <set target="target_c" op="add" value="1"/>
  </rule>
  <rule on="event:TEMP_SENSOR">
    <set target="target_c" op="set" value-from="arg"/>
  </rule>
</rules>
<nav>
  <go cmd="GO_SETTINGS" screen="settings"/>
</nav>
```

- `op`: `set` / `add` / `toggle` / `clamp`；`set`/`add` 需要 `value` 或 `value-from="arg|current"`。
- `toggle` 只对 bool；`clamp` 用 subject 的 min/max。
- `nav` 在 rules 之后执行。
- **禁止**复杂逻辑/脚本；超出表能力时写 `app/src/user_*.c` 钩子，并用 scenario 兜底。

### 4.12 scenarios / shots / questions

与 IR 一一对应：

```xml
<scenario name="nav">
  <cmd name="GO_SETTINGS"/>
  <expect screen="settings"/>
</scenario>
<scenario name="slider">
  <set widget="temp_slider" value="25"/>
  <expect subject="target_c" value="25"/>
</scenario>
<scenario name="tap">
  <tap widget="child_lock_switch"/>
  <expect widget="child_lock_switch" value="1"/>
</scenario>
<scenario name="event">
  <event name="TEMP_SENSOR" arg="18"/>
</scenario>
```

- `<expect>` 支持 `subject` + `value`、`screen`、`widget` + `value|text`。
- `<shots><shot name screen><set subject value>`；批准至少一张。
- `<questions><question id severity status answer>`：blocking 未答会阻止批准。

## 5. 组件复用（P1）

```xml
<components>
  <component name="stat_card">
    <param name="title"/>
    <param name="value"/>
    <obj radius="card" bg="panel">
      <label bind="$title" .../>
      <label bind="$value" .../>
    </obj>
  </component>
</components>
...
<use component="stat_card" title="temp" value="target_c"/>
```

组件是**编译期展开**，不引入运行时开销；稳定 ID 由 `component/instance` 派生。
P0 只冻结语法位置，编译器在 P1 实现。

## 6. 编译与诊断

`aiui ui compile`（或 `aiui live` 内部）执行：

1. 解析（`xml.parsers.expat`，带行/列）；
2. 校验（§8）；
3. 生成规范 IR（P0 先输出 `prototype.spec.json` v1；P1 输出 `ui.bin`）；
4. 输出编译产物哈希。

诊断结构（与现有错误结构对齐）：

```json
{"severity":"error","code":"UI004","file":"design/app.ui.xml","line":12,"column":7,
 "path":"/screens/0/root/children/2", "message":"button requires id",
 "hint":"add id=\"btn_plus\""}
```

## 7. 与 IR / LVGL 9.5.0 的关系

```
标记属性            → 规范 IR（prototype.spec.json v1）      → LVGL 9.5.0
<label>             → node.type = "label"                  → lv_label_create
bind/prop/fmt       → node.bind {subject, prop, fmt}        → aiui_bind / lv_label_set_text
cmd/event/on        → node.events [{on, cmd|event}]         → AIUI_BIND_CLICK_CMD / *_EVENT
col/row             → node.layout {type:"flex", dir:...}    → lv_obj_set_flex_flow
abs                 → node.layout {type:"abs", pos, size}   → lv_obj_set_pos/size
样式属性            → node.style {key: value}               → lv_obj_set_style_*
theme token         → 解析为具体值                            → lv_color_hex / lv_font_t
```

- 控件/样式/事件清单由 `ui_vocab.py` 与 `lvgl95_vocab.json` 共同约束；
  `middleware/tests/python/test_ui_vocab.py` 保证没有 9.6/手抄漂移。
- 任何标记能力若在 9.5.0 找不到真实映射，编译期报 `UI008` 并拒绝。

## 8. 错误码（标记前端）

| code | 含义 |
|---|---|
| `UI001` | XML 格式错误 |
| `UI002` | 未知元素 |
| `UI003` | 未知属性 |
| `UI004` | 缺少必填属性 |
| `UI005` | 属性值非法/越界 |
| `UI006` | 重复 id |
| `UI007` | 未知引用（subject/command/event/screen/asset/token） |
| `UI008` | LVGL 9.5.0 不支持的能力 |
| `UI009` | 布局冲突（flex/abs 混用、root 非 abs 等） |
| `UI010` | 版本不匹配（标记/LVGL/清单） |
| `UI011` | 控件不支持该属性/事件 |
| `UI012` | 重复组件/参数 |

编译 IR 后的语义校验继续使用现有 `SPxxx` 错误码。

## 9. 硬约束

- 只允许 LVGL 9.5.0 策展子集；禁止 9.6-only 特性、LVGL Pro XML 语法、`rules_js`。
- 禁止在标记里写任意 C/JS/CSS/表达式；复杂逻辑进 `app/src/user_*.c`。
- 稳定 ID 必须全局唯一；重命名 = 破坏性变更，需 `--adopt`/迁移。
- 生成的 `ui.bin`/IR/HTML/C 都是产物，不手改；`lint` 会检出漂移。
- 标记的 canonical JSON 哈希是批准/回执的一部分。
