# HTML-PROTO v1 — 固定格式原型规范（legacy）

> 状态：P0-A 已实现（`middleware/generator/aiui/proto/`）。本文是 legacy 兼容路径的
> 规范性文档；**新主路径是声明式 UI 标记 + 真实 LVGL 实时设备**，见
> [`UI-MARKUP.md`](UI-MARKUP.md)、[`UI-BIN.md`](UI-BIN.md)、[`LIVE-API.md`](LIVE-API.md)。
> HTML 不再作为批准真源；`design build` 仅保留为可选快照/迁移兼容。
> 用法见 `middleware/skills/aiui-prototype/SKILL.md`；总流程见 `WORKFLOW.md`。

## 1. 它是什么

固定格式 HTML 原型是**设计真源**：一个自包含的 `.html` + 内嵌 spec + 固定运行时 +
设计期 IO 面板。用户在浏览器里看/点/改，AI 只改 `prototype.spec.json`。

**硬约束**：原型只允许表达 LVGL 能渲染的子集。校验器拒绝无法映射的样式/控件，
因此「用户在 HTML 里满意」蕴含「LVGL 能实现」。

不是自由网页：
- 不要手改 `prototype.html`；
- 不要写任意 CSS/JS 到设备画布里；
- 不要用 HTML 语义去猜业务（规则写在 spec）。

## 2. 文件

```
design/
  prototype.spec.json      可编辑设计源（唯一人工入口）
  prototype.html           构建产物（固定运行时 + 内联 spec/字体/图片）
  brief.md                 grill 记录与假设台账
  evidence.json            输入清单
  assets/                  图片/字体
  shots/                   精确尺寸参考截图 + index.json
  approved/                prototype.{html,spec.json} + approval.json（冻结）
```

## 3. spec 顶层

| 字段 | 必填 | 说明 |
|---|---|---|
| `proto_version` | 是 | 必须为 `1` |
| `meta` | 是 | `name`, `display{width,height,color_depth}`, `input`, `language`, `lvgl_target` |
| `theme` | 是 | `colors`, `fonts`, `radius`, `space` |
| `assets` | 否 | `{id,kind,path,origin,license}` |
| `subjects` | 建议 | `{name,type,init,min,max,values,unit,storage,max_len,exposed}` |
| `commands` | 否 | `{name,arg:"none"|"int",exposed}` |
| `events` | 否 | `{name,arg,exposed}` |
| `screens` | 是 | `{id,root}`；root 必须 `obj` + abs 全屏 |
| `nav` | 否 | `{cmd,screen}` |
| `rules` | 否 | `{on:{cmd|event},do:[op]}` |
| `scenarios` | 建议 | 见 §6 |
| `shots` | 是 | `{name,screen,set}`；批准至少 1 张 |
| `open_questions` | 否 | `{id,severity,status,question,answer}` |
| `source` | 否 | `{kind,path}` |

### 命名

- subject/command/event：`[A-Za-z][A-Za-z0-9_]*`，三类全局不重名（大小写不敏感）。
- node/screen/asset/shot：`[a-z][a-z0-9_]*`。
- 保留名：subject `SCREEN`、event `SCREEN_READY`（生成器追加，spec 禁止声明）。

## 4. 控件与属性

| type | 容器 | props | bind prop | events |
|---|---|---|---|---|
| `obj` | 是 | — | hidden, disabled | click, long_press |
| `label` | 否 | text | text, hidden, disabled | click |
| `button` | 是 | text | hidden, disabled | click, long_press |
| `image` | 否 | src(asset id) | hidden, disabled | click |
| `slider` | 否 | value,min,max | value | value_changed |
| `arc` | 否 | value,min,max | value | value_changed |
| `bar` | 否 | value,min,max | value | value_changed |
| `switch` | 否 | checked | checked | checked |
| `checkbox` | 否 | text,checked | checked | checked |
| `dropdown` | 否 | options,selected | selected | value_changed |
| `roller` | 否 | options,selected,visible_rows | selected | value_changed |
| `led` | 否 | color | hidden, disabled | — |
| `line` | 否 | points[[x,y]] | hidden, disabled | — |

### layout

- `{"type":"abs","pos":[x,y],"size":[w,h]}`
- `{"type":"flex","dir":"row|column","gap":n,"pad":n,"align_main":start|center|end|space_between|space_around,"align_cross":start|center|end|stretch,"size":[w,h]?}`
- root 只能是 abs，且覆盖 `display`。

### style（LVGL 子集）

`bg_color bg_opa text_color text_opa border_color border_width border_opa radius pad_all pad_x pad_y opa font text_align letter_space line_space shadow_width shadow_color shadow_opa`

- 颜色/圆角/间距/字体优先引用 `theme` token；字面量产生 `SP030` 警告。
- 不透明度 0..255；`font` 必须引用 `theme.fonts`。

### 绑定与格式化

- 数字→文字必须带 `fmt` 且包含 `%d`/`%s`；subject 有 `values` 时可省略。
- 双向输入在原型里本地更新 subject 后再发事件；M 侧把事件当事实。
- `hidden`/`disabled` 的绑定值按 truthy 解释。

## 5. rules / nav

```json
{"on":{"cmd":"TEMP_UP"},"do":[{"target":"target_c","op":"add","value":1}]}
```

- `op`: `set` / `add` / `toggle` / `clamp`；`set/add` 需要 `value` 或 `value_from: arg|current`。
- `toggle` 只对 bool；`clamp` 用 subject 的 min/max。
- 切屏：`{"goto":"settings"}` 或顶层 `nav`（命令 → 屏幕）。
- 规则按声明顺序执行；`nav` 在规则之后。
- 超出表能力的复杂逻辑：`rules_js` **仅限 legacy HTML 原型**（且必须人工落到
  `presenter.c`）；在 live 标记/审计里 `rules_js` 是 **error（`L027`）**，新设计不要用。
  优先把可表达逻辑写进 `rules`/`nav`，其余写 `app/src/user_*.c` + scenario/trace 兜底。

## 6. scenarios

步骤二选一：`cmd`/`event`/`tap`/`set`/`expect`。

```json
{"name":"settings_controls","steps":[
  {"cmd":"GO_SETTINGS"},
  {"set":"brightness_slider","value":40},
  {"expect":{"subject":"brightness","value":40}},
  {"tap":"child_lock_switch"},
  {"expect":{"widget":"child_lock_switch","value":1}},
  {"expect":{"screen":"settings"}}
]}
```

- `tap` 只对当前屏有效；开关 tap 切换；滑杆 `set` 写 subject 并发事件。
- `aiui design check --render` 跑全部 scenario；页面 `?selftest=1` 同样执行。
- 失败会阻止 approve。

## 7. 构建与渲染

`aiui design build`：
1. 校验（错误码见 §9）。
2. 字体：读取 theme.fonts 的 file，base64 进 boot 脚本；运行时用
   `new FontFace(family, ArrayBuffer)` 注册。**不用 CSS data-URI `@font-face`**：
   无头 Chrome 会随机 `NetworkError`，导致文字时隐时现。
3. 图片：data URI；字体/图片去重。
4. 输出自包含 HTML（默认上限 8 MB，超限警告）。

`aiui design shot`：
- 用 CDP（不是 `chrome --screenshot`）设置精确视口 `width×height`、DPR=1。
- 等 `document.fonts.ready` + 2 帧后截图；字体加载失败会报错重试，不会截到缺字画面。
- URL：`?shot=1&screen=<id>&set=k:v,k:v`。
- 输出 `design/shots/<name>.png` + `index.json`（含 spec/html 哈希）。

其他模式：
- `?panel=0` 隐藏设计期 IO 面板。
- `?selftest=1` 跑 scenarios，把结果写入 `#aiui-selftest`。
- `aiui design serve`：本地 http + 自动刷新；不修改磁盘上的 HTML。

## 8. IO 面板（设计期）

由 spec 生成，位于画布外，包含：
- Screens 导航；
- Commands / Events 按钮（`exposed!=false`）；
- Subjects 控件（int 滑杆、bool 开关、string 输入）——直接改状态，模拟 M 侧发布；
- Scenarios 运行与结果；
- Record：点击记 tap、拖动记 set，可导出 scenario JSON；
- State 检查器。

注意：面板是设计期工具，不是最终 PC 面板；两者共用控制面模型，但运行后端不同。

## 9. 校验错误码

| code | 严重度 | 含义 |
|---|---|---|
| `SP001` | error | 顶层/版本/meta 缺失 |
| `SP002` | error | display/input/language |
| `SP003` | error | theme colors/radius/space |
| `SP004` | error | theme fonts（family/builtin/file、size） |
| `SP005` | error | assets（id/kind/origin/path/license） |
| `SP006` | error | subjects（命名/类型/范围/init） |
| `SP007` | error | commands/events |
| `SP008` | error | screens |
| `SP009` | error | 节点类型/属性/children |
| `SP010` | error | layout |
| `SP011` | error | style 键/取值 |
| `SP012` | error | bind prop/subject/fmt |
| `SP013` | error | 事件映射 |
| `SP014` | error | nav |
| `SP015` | error | rules |
| `SP016` | error | scenarios |
| `SP017` | error | shots |
| `SP018` | error | open_questions |
| `SP019` | error | 保留名 |
| `SP020` | warning | 未引用素材 |
| `SP021` | warning/error | 单屏节点数 |
| `SP022` | warning | HTML 过大 |
| `SP030` | warning | 字面样式绕过 token |
| `SP031` | warning | 系统字体/非 9.x 目标 |
| `GATE001` | warning | blocking 问题未答（approve 会拒绝） |

错误结构：`{severity,code,path,message,hint}`，`path` 是 JSON Pointer。

## 10. 审批与真源（legacy 兼容；不再新建）

**新设计的批准走 live 回执**：`design/app.ui.xml` → `aiui live` 人类控制台批准 →
`design/approved/receipt.json` → `aiui design approve --receipt`（见 `LIVE-API.md` §4、
`WORKFLOW.md` §4.1）。`design approve --confirmation` 单独使用已**被拒绝**
（`E_GATE` / `GATE_RECEIPT`）；没有 CLI/MCP 自批入口。本节的 HTML 批准规则只用于
**既有冻结项目**（如 `test_examples/demo-2s`）：

`aiui design approve`（legacy 校验路径）检查：
1. spec 0 error；
2. 所有 shots 渲染且哈希匹配当前 spec/html；
3. scenarios 全过；
4. brief 存在；
5. 无 blocking 未答问题；
6. 旧 `approval.json` 存在且 spec/HTML/shot 哈希一致（确定性 build(spec) 也必须
   一致；手写/过期 `prototype.html` 被拒）。

既有冻结产物：
```
design/approved/
  prototype.html
  prototype.spec.json
  approval.json   {spec_sha256, html_sha256, shots{name:sha}, approved_by, confirmation, created_at}
```
- spec 哈希是**规范 JSON 哈希**（排序、紧凑）；HTML 是文件哈希。
- 任何 spec/build 变化 → approval 失效，`gen` 拒绝（`GATE_STALE`/`GATE_CORRUPT`）。
- `aiui gen` 只读 approved HTML 内嵌的 spec，不读工作副本。
- legacy 批准被 `lint`/`design check`/`gen`/`extract` 接受时带 `GATE_LEGACY` 警告（lint 中为
  `L009`）：只有旧哈希校验，没有回执/覆盖率/构建证明。迁移：加 `design/app.ui.xml` →
  `aiui live` → 人类控制台批准 → `design approve --receipt`。
