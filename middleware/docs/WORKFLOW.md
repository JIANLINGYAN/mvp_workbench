# aiui 工作流规范

> 状态：**live 路径默认**（UI-MARKUP + `aiui live` 真实 LVGL + 人类回执批准）；
> P0-A/P0-B 的 HTML 原型与 C 生成/构建/verify 保留为 **legacy 兼容**（`demo-2s`）。
> 标记规范见 `UI-MARKUP.md`/`UI-BIN.md`/`LIVE-API.md`；legacy 原型规范见
> `PROTO-SPEC.md`；Agent 指南见 `middleware/skills/`；布局见 `REPO-LAYOUT.md`。

## 1. 为什么是「设计优先」

直接让 AI 写 LVGL C，是在上千个 API/枚举/样式/单位里闭眼搜索，且没有编译器/渲染器在环。
本组件把流程改成（默认 live 路径）：

```
输入 → grill → design/app.ui.xml（UI-MARKUP；可先由 evidence 生成 design/draft.ui.xml）
     → aiui live（真实 LVGL 帧 + 热重载 + 控制台）
     → 人类在控制台 review/录 trace/输入自己的批准语
     → design/approved/receipt.json → aiui design approve --receipt
     → 确定性投影（contract/IR/ui.bin）→ lint / gen --check
```

legacy HTML 路径（仅既有项目/`demo-2s`）：

```
输入 → grill → 固定格式 HTML 原型 → 旧 approval.json（冻结）→ 确定性投影 → 生成 C/验证
```

- 设计真源是**人/Agent 都能读**的声明式标记（legacy 为 HTML spec）；
- 批准是**回执 + 哈希锁定**的硬门禁：只有人类在 live 控制台产生的回执能冻结批准；
  `--confirmation` 单独使用被拒绝；
- 代码/投影只从批准产物确定性生成，手改会被检出；
- 视觉/行为变化必须回 live 重新 review + 新回执，避免「代码和验收面不是一回事」。

## 2. 阶段机

| stage | 进入 | 退出条件 |
|---|---|---|
| `intake` | `design ingest` | 有 evidence |
| `grill` | ingest 后 | blocking 问题 answered + `design/brief.md` 完整 |
| `prototype` | 标记草稿可编译（legacy：`design build`） | `design/app.ui.xml` 可编译 |
| `review` / `live` | `aiui live` 会话打开、真实帧可看 | 人类在控制台批准（写回执） |
| `approved` | `aiui design approve --receipt` | `aiui extract` / `aiui gen` |
| `extracted` | live：`extract`/`gen` 投影 contract/IR/ui.bin | 固件 C codegen（后续） |
| `generated` | legacy：`aiui gen` 写出 C/sim/tests | `aiui build` + `aiui test` |
| `verified` | `aiui verify` 全绿（legacy） | 人类验收包（legacy） |
| `accepted` | 人类在 review 中 Accept（legacy） | 上板 |
| `ported` | 设备接入 | — |

live 项目没有 `generated`/`verified`（当前里程碑无固件 C codegen/verify）；`status` 的
阶段停在 `approved`/`extracted`，`next_actions` 给出 `gen --check`/`lint` 与
`firmware codegen pending`。legacy 项目保持旧阶段机。

状态存 `.aiui/workflow.json`：`stage`、`gates`（`live`/`receipt`/`audit`/`verified`…）、
`hashes`、`open_questions`、`approval`、`next_actions`。CLI 与 MCP 共用；换会话/换
Agent 从 `next_actions` 续跑（live 项目以 `aiui live --project .` 开头）。

## 3. 命令

### live（默认路径）

| 命令 | 作用 |
|---|---|
| `aiui live` | 启动实时会话 + 控制台（`--sim auto/real/stub`，默认 8787；`--json` 单行 banner） |
| `aiui live status/send/shot/scenario/inspect/apply` | 控制运行中的会话（HTTP，LIVE-API §3/§5） |
| `aiui design approve --receipt <file>` | **唯一批准入口**：校验人类回执并冻结（`--dry-run` 只检查） |
| `aiui design reopen` | 撤销批准（改标记后重走 live） |
| `aiui extract` / `aiui gen [--check]` | live 投影 contract/IR/ui.bin；`gen --check` 比对哈希 |
| `aiui lint` | 回执/投影/审计/手改（`L001`–`L012`、`L020`–`L027`、`L009`） |
| `aiui design ingest` | 收编输入到 `design/evidence.json`（草稿来源） |
| `aiui status` / `doctor` | 阶段/门禁/下一步；环境与项目健康（live 不需要浏览器） |
| `aiui mcp-manifest` | 输出 MCP 工具定义（28 个） |

### legacy HTML / 生成 C（兼容）

| 命令 | 作用 |
|---|---|
| `aiui design new` | 创建旧 spec + brief + evidence |
| `aiui design build/serve/shot/preview` | 旧固定格式 HTML 构建/预览/截图（CDP，需浏览器） |
| `aiui design check [--render]` | 旧 HTML 门禁；`--render` 截图+scenario；live 项目自动走 live 检查 |
| `aiui design approve --confirmation` | **不再接受**（`E_GATE`/`GATE_RECEIPT`）；仅 `--receipt` 可用 |
| `aiui gen [--plan/--adopt/--new]` | 旧路径：投影 + C 工程（screens/binds/sim/tests）+ manifest |
| `aiui build [--clean]` | 编译 `build/sim_sdl` 与测试 |
| `aiui test` | 跑契约/UI/场景 C 测试 |
| `aiui verify [--strict]` | 构建+测试+像素热力图+结构 F1+性能+泄漏门禁 |
| `aiui perf` / `aiui size` | 堆与帧耗时 / section 体积 |
| `aiui sim` / `aiui panel` | SDL 仿真器 / Web 开发面板 |
| `aiui acceptance package` | 原生 review + 人类报告（需 verify 绿；当前仅 legacy 生成 C） |
| `aiui acceptance status/accept/reject` | 人类最终验收记录 |
| `aiui import lvgl-c` / `ref` / `figma` | IDE 导出 C / 参考素材 / Figma → evidence/spec 草稿 |
| `aiui install` / `fetch-lvgl` / `init` | 组件分发/拉取 LVGL/脚手架 |
| `aiui version` | 版本 |

live 验收 fixture 见 `test_examples/ui-markup/`；legacy 冻结样例见
`test_examples/demo-2s/`（`gen --check`/`lint` 带 `GATE_LEGACY` 警告）。

全局：`--debug` 打 traceback；每个子命令支持 `--json`（`version`/`serve` 等除外）。

退出码：`0` 通过 / `1` 门禁或校验失败 / `2` 用法错误 / `3` 环境错误（浏览器、字体等）。

## 4. 门禁

### 4.1 approve（live 默认路径）

**唯一入口**：`aiui design approve --project <dir> --receipt <file> --json`。
`--confirmation` 单独使用 → `E_GATE`（details `gate: GATE_RECEIPT`，不写任何东西）；
MCP 无 approve 工具。`--dry-run` 只检查不写、不消耗 nonce。

全部满足才冻结（服务端控制台强制 + CLI 复核）：
1. 回执存在且合法：schema `aiui.live_receipt/1`、`phrase`/`reviewer` 非空、
   `channel=live-console`；`spec_sha256`/`ui_bin_sha256`/`build_sha256` 与当前标记、
   确定性 `ui.bin`、`.aiui/live/build/aiui_live_sim` 一致；占位哈希视为伪造
   （`GATE_ARTIFACT_FORGED`）；
2. 每屏有 reviewed 截图，shots index 携带同一组哈希、截图字节匹配回执与 index
   （`GATE_SHOTS`）；
3. trace 在 `design/traces/` 存在且哈希匹配、录于同一设计、只引用存在的
   widget/command/event/subject；
4. 覆盖率完整（每个交互控件/命令/事件被 scenario 或 trace 覆盖），或每个未覆盖项有
   人类确认的 waiver（`by` 非空且非 agent）；waiver 不豁免结构/占位/`rules_js`；
5. `design/brief.md` 非空；`open_questions` 无 blocking 未答；静态审计 L020–L027 0 error
   （`GATE_AUDIT`）；
6. session：nonce 格式合法、`started_at <= approved_at`、会话/回执年龄在 TTL 内
   （默认 30 min；CLI 校验 `AIUI_RECEIPT_TTL_MINUTES`）、nonce 未在 ledger 中
   （`GATE_RECEIPT`）——**一次性**，重放/重批被拒。

成功写：`design/approved/{app.ui.xml, ui.bin, receipt.json, approval.json}`；登记
`.aiui/receipt_ledger.json`；`stage=approved`。回执/账本/字段细节见 LIVE-API §4。

legacy HTML 项目（无 `design/*.ui.xml`）：`design approve --receipt` 被拒
（`GATE_RECEIPT`，提示迁移）；旧 `approval.json` 仍按旧哈希校验，`lint`/`check`/`status`
带 `GATE_LEGACY` 警告（`L009`）。**不能新建 legacy 批准。**

### 4.2 gen / extract

live 模式（存在 `design/*.ui.xml`）：
- `aiui extract`：校验回执/审计 → 写 `contract/contract.json`、`ui/ui.ir.json`、
  `ui/ui.bin`（确定性投影；`ui.bin` 哈希 = `receipt.ui_bin_sha256`）；
- `aiui gen`：幂等打包（已最新则 `up_to_date=true`）；`next` 为
  `firmware codegen pending`；
- `aiui gen --check`：不写文件，比较 contract/IR/`ui_bin` 哈希与批准设计；不一致退出 1；
- 任一批准/回执/审计不符 → `GATE_APPROVED` / `GATE_STALE` / `GATE_CORRUPT` /
  `GATE_RECEIPT` / `GATE_ARTIFACT_FORGED` / `GATE_AUDIT`，退出码 1。

legacy HTML 模式：
- 必须有 `design/approved/approval.json`，且：
  - approved spec 的规范 JSON 哈希 = `approval.spec_sha256`；
  - approved HTML 文件哈希 = `approval.html_sha256`；
  - approved HTML 内嵌 spec 的规范哈希 = `approval.spec_sha256`；
  - 当前工作 spec 的规范哈希 = `approval.spec_sha256`；
  - 确定性 build(spec) 的 HTML 哈希 = `approval.html_sha256`（手写/过期 HTML 被拒）；
  - shots index html hash 与截图哈希 = approval。
- 任一不满足 → `GATE_APPROVED` / `GATE_STALE` / `GATE_CORRUPT` / `GATE_SHOTS`，退出码 1。
- `gen --check` 不写文件，只比较投影哈希与 contract_gen 是否存在；不一致退出 1。

### 4.3 手改/审计检测（`aiui lint`）

- 投影（live：contract/IR/ui.bin；legacy：contract/IR/panel/presenter plan/scenarios/
  reference）与批准设计不一致（`L001` 缺失、`L002` 漂移）；
- `.aiui/manifest.json` 里文件缺失/被改（`L004`/`L005`）；
- `app/**` 引入 LVGL（`L006`）；`ui/**` 调 `aiui_pub_*`（`L007`）；
- approved HTML 哈希不一致（`L008`，legacy）；
- legacy 批准警告（`L009`，即 `GATE_LEGACY`）；
- 静态完整性审计（live，`L020`–`L027`）：
  - `L020` 交互控件无 scenario/trace 覆盖（error；唯一可被人类 waiver 豁免的项）；
  - `L021` subject 未被绑定；`L022`/`L023` command 无 producer/consumer；
  - `L024`/`L025` event 无 producer/consumer；`L026` 占位文本；
  - `L027` 出现 `rules_js`（error，不是 warning）。
- 回执/批准/构建链错误（`GATE_RECEIPT`/`GATE_ARTIFACT_FORGED`/`GATE_SHOTS`/
  `GATE_AUDIT`）在 `lint`/`check`/`extract` 中也直接报 error。

## 5. 目录与归属

```
.aiui/
  workflow.json        阶段/门禁/哈希（CLI/MCP 共写）
  manifest.json        生成物哈希（legacy）
  receipt_ledger.json  已接受回执 nonce 账本（live，不手改）
  live/                沙盒：ui.bin、ui.ir.json、contract/、app/、sim/、build/aiui_live_sim（不手改）
  approved/            live：app.ui.xml + ui.bin + receipt.json；legacy：prototype.* + approval.json
  reports/             （verify 里程碑，legacy）
design/
  app.ui.xml           设计真源（live，可改；仅 UI-MARKUP）
  draft.ui.xml         evidence → 草稿（可改；审后推广为 app.ui.xml）
  brief.md             可改（approve 要求非空）
  evidence.json        可改（design ingest 产出）
  traces/*.json        人类交互 trace（scenario record 写；批准必需，不手改）
  shots/               截图 + index.json（live：真实帧；legacy：参考图）
  assets/              素材（live 沙盒暂不加载图片/外部字体）
  prototype.spec.json  legacy 人工/Agent 可改
  prototype.html       legacy 构建产物，不手改
contract/
  contract.json        投影，不手改
  gen/contract_gen.{h,c}  legacy 投影/C，不手改
ui/ui.ir.json          投影，不手改
ui/ui.bin              live 运行时二进制（extract 写；= receipt.ui_bin_sha256）
panel/panel.json       legacy 投影，不手改
app/presenter.plan.json legacy 投影，不手改
tests/scenarios/gen/   legacy 投影，不手改
reference/             legacy 投影，不手改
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
- 组件版本 `0.3.0`；proto v1；IR v1；contract v2；UI-MARKUP v1；UI-BIN v1；LIVE-API v1；
  receipt schema `aiui.live_receipt/1`；trace schema `aiui.live_trace/1`。
- 工具链：Python 3.10+ 标准库；live 需要 gcc/CMake/SDL2/LVGL 9.5.0（**不需要浏览器**）；
  无头 Chrome/Edge 仅 legacy HTML 设计阶段需要；Node 仅字体转换可选。
- **live 默认、HTML legacy**：新设计写 `design/app.ui.xml`；HTML 仅旧项目/`demo-2s`。
  标记中禁止 HTML/CSS/JS、`rules_js`、自由 C。
- 回执非密码学签名：防 Agent 自批/疏忽 + 可审计 trace/ledger；本机恶意进程范围外。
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

已实现并测试：live 标记路径（A 前端 / B `ui.bin` / C loader / D 真实沙盒 sim + 热重载 /
E 控制台 LIVE-API / F inspect+原子回写 / G CLI+MCP / H evidence→草稿 / I 回执门禁+构建链+
静态审计+ledger）、legacy HTML 设计闭环与 C 生成/构建/测试/verify、像素/结构/性能/泄漏
门禁、Web 开发面板、MCP 28 工具（无 approve）、源码级 LVGL C 导入、便携工具链。

未完成/已知缺口：
- **固件 C codegen from markup**（live 路径止于回执 + contract/IR/ui.bin 投影；
  `build/test/verify/acceptance package` 仅 legacy 生成 C）；
- **live 沙盒图片/外部字体**（当前 asset-free、内置 Montserrat 14/28 最近档）；
- **live 场景 reset**（场景从当前状态执行；先 scenario 再手动交互；后续可加
  `POST /api/reset`）；
- **demo-2s 迁移到 UI-MARKUP**（保持 legacy/frozen，单独排期）；
- **live 像素/结构/泄漏 verify 门禁**（当前以真实帧 + 回执 + 覆盖率/审计为证据）；
- Figma REST、原生 IDE 工程文件、外部 HTML DOM 结构导入；
- LVGL C **运行时**内省（当前是源码级）；
- CJK 字体、设备 UART/TCP 传输桥、ASAN/fuzz 进 verify、Windows/9.3/9.6 矩阵；

## 9. P0：运行时 UI 数据契约（已落地；边界见 §8.7）

目标：把“设计真源 + 人工验收面”从 HTML 预览切到**声明式 UI 标记 + 真实 LVGL
实时设备**；HTML-PROTO 仅保留为 legacy 兼容/可选快照。现状：**live 路径默认**，
HTML legacy；架构/契约/实现/测试/回执门禁已合入，缺口见 §8.7 与 README。

- [`UI-MARKUP.md`](UI-MARKUP.md)：`design/*.ui.xml` 语法；只暴露 LVGL **9.5.0**
  策展子集，机器可读清单为 `middleware/generator/aiui/lvgl95_vocab.json`。
- [`UI-BIN.md`](UI-BIN.md)：标记编译后的运行时二进制；桌面 sim 与固件共用。
- [`LIVE-API.md`](LIVE-API.md)：`aiui live` 控制台/CLI/MCP 契约；批准走现场回执。
- 版本闸门：`lvgl95_vocab.json` 由 `middleware/tooling/scripts/gen_lvgl_vocab.py`
  从 `tools/opt/lvgl-9.5.0` 源码生成；`middleware/tests/python/test_ui_vocab.py`
  交叉校验策展词汇，禁止 9.6/Pro-XML 漂移。
- 并行 fixture：`test_examples/ui-markup/`；LIVE-API 桩：
  `middleware/tests/python/fixtures/ui_live_stub.py`。
- 验收/基准脚本：`middleware/tooling/scripts/live_smoke.py`（真实 sim 回执链 smoke）、
  `bench_live.py`（冷启动/热重载/schema 重建）；CI 见 `CI.md`。
- 性能（本机）：冷启动 13.2–13.6 s；A+B 3.4 ms；属性热重载中位 18–20 ms / 最大
  23–28 ms；schema 重建 1.11–1.16 s（详见 LIVE-API §8.2）。
