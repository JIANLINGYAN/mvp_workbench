# aiui 工作流规范

> 状态：P0-A（设计闭环）与 P0-B（C 生成/构建/verify）已实现；P1 导入/增量/验收部分完成。
> 原型规范见 `PROTO-SPEC.md`；Agent 指南见 `middleware/skills/`；布局见 `REPO-LAYOUT.md`。

## 1. 为什么是「设计优先」

直接让 AI 写 LVGL C，是在上千个 API/枚举/样式/单位里闭眼搜索，且没有编译器/渲染器在环。
本组件把流程改成：

```
输入 → grill → 固定格式 HTML 原型 → 用户批准 → 确定性投影 → 生成/验证
```

- 原型是**人/Agent 都能读**的唯一设计入口；
- 批准是**哈希锁定**的硬门禁，不是口头约定；
- 代码只从批准产物投影，手改会被检出；
- 视觉/行为变化必须回设计重批，避免「代码和验收图不是一回事」。

## 2. 阶段机

| stage | 进入 | 退出条件 |
|---|---|---|
| `intake` | `design new/ingest` | 有 spec + evidence |
| `grill` | ingest 后 | blocking 问题 answered + brief 完整 |
| `prototype` | spec 可校验 | `design build` 成功 |
| `review` | `design shot` 成功 | 用户明确通过 |
| `approved` | `design approve` | `aiui gen` |
| `extracted` | `aiui gen` | C 代码生成/构建（P0-B） |
| `generated` | `aiui gen` 写出 C/sim/tests | `aiui build` + `aiui test` |
| `verified` | `aiui verify` 全绿 | 人类验收包 |
| `accepted` | 人类在 review 中 Accept | 上板 |
| `ported` | 设备接入 | — |

状态存 `.aiui/workflow.json`：`stage`、`gates`、`hashes`、`open_questions`、`approval`、
`next_actions`。CLI 与 MCP 共用；换会话/换 Agent 从 `next_actions` 续跑。

## 3. 命令

| 命令 | 作用 |
|---|---|
| `aiui doctor` | 环境/项目健康（浏览器必需；C 工具链 P0-B 需要） |
| `aiui status --json` | 阶段、门禁、问题、下一步 |
| `aiui design new` | 创建 spec + brief + evidence |
| `aiui design ingest` | 收编输入到 evidence |
| `aiui design build` | 校验 + 构建自包含 HTML |
| `aiui design serve` | 本地预览 + 自动刷新 |
| `aiui design shot` | 精确尺寸参考截图（CDP） |
| `aiui design preview` | 单屏/单状态截图 |
| `aiui design check [--render]` | 重算门禁；`--render` 同时截图+跑 scenario |
| `aiui design approve` | 冻结批准（需用户原话） |
| `aiui design reopen` | 撤销批准 |
| `aiui gen [--check]` | 投影 + C 工程（screens/binds/sim/tests）+ manifest |
| `aiui build [--clean]` | 编译 `build/sim_sdl` 与测试 |
| `aiui test` | 跑契约/UI/场景 C 测试 |
| `aiui verify [--strict]` | 构建+测试+像素热力图+结构 F1+性能+泄漏门禁 |
| `aiui perf` / `aiui size` | 堆与帧耗时 / section 体积 |
| `aiui sim` / `aiui panel` | SDL 仿真器 / Web 开发面板 |
| `aiui acceptance package` | 原生 review + 人类报告（需 verify 绿） |
| `aiui acceptance status/accept/reject` | 人类最终验收记录 |
| `aiui import lvgl-c` | IDE 导出 C → spec 草稿 |
| `aiui install` / `fetch-lvgl` / `init` | 组件分发/拉取 LVGL/脚手架 |
| `aiui lint` | 投影漂移/手改/分层检查 |
| `aiui mcp-manifest` | 输出 MCP 工具定义 |
| `aiui version` | 版本 |

全局：`--debug` 打 traceback；每个子命令支持 `--json`（`version`/`serve` 等除外）。

退出码：`0` 通过 / `1` 门禁或校验失败 / `2` 用法错误 / `3` 环境错误（浏览器、字体等）。

## 4. 门禁

### 4.1 approve

全部满足：
1. `design/prototype.spec.json` 校验 0 error；
2. `design/shots/` 全部成功且 `index.json` 的 spec 哈希匹配当前 spec；
3. 有 scenarios 时全部通过；
4. `design/brief.md` 非空；
5. `open_questions` 无 `severity=blocking` 且 `status!=answered`；
6. `--confirmation` 是用户原话，`--by` 非空。

`--dry-run` 只检查不写。`--no-render` 仅调试用。

### 4.2 gen

- 必须有 `design/approved/approval.json`，且：
  - approved spec 的规范 JSON 哈希 = `approval.spec_sha256`；
  - approved HTML 文件哈希 = `approval.html_sha256`；
  - approved HTML 内嵌 spec 的规范哈希 = `approval.spec_sha256`；
  - 当前工作 spec 的规范哈希 = `approval.spec_sha256`。
- 任一不满足 → `GATE_APPROVED` / `GATE_STALE` / `GATE_CORRUPT`，退出码 1。
- `gen --check` 不写文件，只比较投影哈希与 contract_gen 是否存在；不一致退出 1。

### 4.3 手改检测

`aiui lint` 检查：
- 投影（contract/IR/panel/presenter plan/scenarios/reference）与批准设计不一致（`L002`）；
- `.aiui/manifest.json` 里文件被改（`L005`）；
- `app/**` 引入 LVGL（`L006`）；
- `ui/**` 调 `aiui_pub_*`（`L007`）；
- approved HTML 哈希不一致（`L008`）。

## 5. 目录与归属

```
.aiui/
  workflow.json        阶段/门禁/哈希（CLI/MCP 共写）
  manifest.json        生成物哈希
  approved/            设计真源
  reports/             （verify 里程碑）
design/
  prototype.spec.json  人工/Agent 可改
  prototype.html       构建产物，不手改
  brief.md             可改
  evidence.json        可改
  assets/              素材
  shots/               参考图
contract/
  contract.json        投影，不手改
  gen/contract_gen.{h,c}  投影，不手改
ui/ui.ir.json          投影，不手改
panel/panel.json       投影，不手改
app/presenter.plan.json 投影，不手改
tests/scenarios/gen/   投影，不手改
reference/             投影，不手改
```

三种文件类别（未来 C 生成沿用）：
- **generated**：每次重生成，手改即报错；
- **seed**：首次生成，之后不覆盖（model/presenter/user hooks）；
- **user**：永不覆盖。

## 6. 输出与错误格式

成功：`{"ok": true, ...}`；失败：`{"ok": false, "error": {"code", "message", "hint", "details"}}`。
校验失败在 `details.issues[]` 里给出 `{severity, code, path, message, hint}`。

Agent 应优先读：
- `status.next_actions`
- `check.checks[]`（哪个门禁没过）
- `error.code` / `error.hint`
- `lint.issues[]`
- `verify`（未来）的 `next_actions`

## 7. 版本与决策

- 目标 LVGL：**9.5.0**（最新稳定 9.6.0，次新稳定 9.5.0；9.5 subject 仍为值类型）。
- 组件版本 `0.3.0`；proto v1；IR v1；contract v2。
- 工具链：Python 3.10+ 标准库；无头 Chrome/Edge（必需）；Node 仅未来字体转换可选。
- `test_examples/html/` 目录：用户准备的外部 HTML 测试素材，**不是**固定格式原型；后续作为导入样本。

## 8. 生成与验证实现

### 8.1 `aiui gen` 的产物

```
contract/gen/aiui/contract_gen.{h,c}
ui/include/{ui_screens.h,ui_runtime.h,ui_assets_gen.h,ui_fonts_gen.h}
ui/src/{ui_screens.c,ui_runtime.c,ui_assets_gen.c,ui_fonts_gen.c,aiui_font_*.c}
app/include/{app.h,app_model.h}
app/src/{app_model.c,presenter.c}
sim/{sim_app.c,CMakeLists.txt}
tests/{test_display.c,m/test_contract.c,v/test_ui.c,v/test_scenarios.c}
budget.json
```

- generated：每次重生成，手改会被 `lint` 检出；
- seed：`app.h`、`presenter.c` 首次写入后不覆盖；
- user：`app/src/user_*`、`tests/scenarios/user/*`、`ui/src/components_user.c`。
- 字体：`lv_font_conv` 可用时把同一 TTF 转成 `ui_font_*`；缺失回退内置
  Montserrat 并写 warning。图片 PNG → `lv_image_dsc_t`。

### 8.2 构建

`aiui build` 自动发现：`tools/bin/cmake|gcc`（便携）→ 系统 cmake/gcc；
LVGL 9.5：项目 `.aiui/vendor/lvgl/9.5.0` → 组件 `tools/opt/lvgl-9.5.0`；
SDL2：项目/组件便携 sysroot → 系统包。

### 8.3 `aiui verify`

顺序：lint → gen 一致性 → build → C 测试 → 逐屏 `SCREEN`/`STATE`/`SNAP` →
像素对比（`budget.json` 的 max_ratio/max_mean）→ 热力图 overlay →
结构 F1（IR 节点 vs `TREE?`，位置容差）→ 200 次切屏 heap 泄漏 →
heap/帧耗时预算 → `report.json` + `report.html`。

fixture 当前结果：home_idle 1.87%、home_warm 2.0%、settings 3.32%，
结构 F1=1.000，泄漏 delta≈0.5KB（阈值 4KB），全部通过。

### 8.4 人类验收包

`aiui acceptance package` 生成 `acceptance/<project>/`：单窗口 `review`（设备 + 按交互
生成的面板）、`report.html`、`run.sh`、`acceptance.json`。详见 `ACCEPTANCE.md`。
`review` 的 Accept/Reject 由 `aiui acceptance status` 同步到 workflow `accepted` 阶段。

### 8.5 增量生成

稳定 ID + 按屏幕拆分 + baseline 冲突检测；详见 `INCREMENTAL.md`。
`aiui gen --plan` 不写盘；默认只写变化文件；手改生成文件会拒绝覆盖。

### 8.6 Web 开发面板

`aiui panel` 启动本地 Web 面板：命令/事件/subject/屏幕/控件 TAP-SET、实时帧、
点击命中、State/Tree/Perf/Log、录制回放、参考对比热力图。详见
`middleware/tooling/devpanel/README.md`。

### 8.7 当前边界

已实现并测试：设计闭环、C 生成、构建、C 测试、像素/结构/性能/泄漏门禁、
Web 面板、MCP 22 工具、源码级 LVGL C 导入、便携工具链。

未完成：
- Figma REST、原生 IDE 工程文件、外部 HTML DOM 结构导入；
- LVGL C **运行时**内省（当前是源码级）；
- CJK 字体、设备 UART/TCP 传输桥、ASAN/fuzz 进 verify、Windows/9.3/9.6 矩阵；

## 9. P0：运行时 UI 数据契约（进行中）

目标：把"设计真源 + 人工验收面"从 HTML 预览切到**声明式 UI 标记 + 真实 LVGL
实时设备**；HTML-PROTO 仅保留为 legacy 兼容/可选快照。

- [`UI-MARKUP.md`](UI-MARKUP.md)：`design/*.ui.xml` 语法；只暴露 LVGL **9.5.0**
  策展子集，机器可读清单为 `middleware/generator/aiui/lvgl95_vocab.json`。
- [`UI-BIN.md`](UI-BIN.md)：标记编译后的运行时二进制；桌面 sim 与固件共用。
- [`LIVE-API.md`](LIVE-API.md)：`aiui live` 控制台/CLI/MCP 契约；批准走现场回执。
- 版本闸门：`lvgl95_vocab.json` 由 `middleware/tooling/scripts/gen_lvgl_vocab.py`
  从 `tools/opt/lvgl-9.5.0` 源码生成；`middleware/tests/python/test_ui_vocab.py`
  交叉校验策展词汇，禁止 9.6/Pro-XML 漂移。
- 并行 fixture：`test_examples/ui-markup/`；LIVE-API 桩：
  `middleware/tests/python/fixtures/ui_live_stub.py`。
