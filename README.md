# aiui — 面向 AI 编程的 LVGL MVP 组件

> 目标：把「参考图 / 网页 / Figma / LVGL IDE 导出 / 既有工程」变成**用户在真实 LVGL
> 设备上先满意的声明式 UI**，再投影成 MVP 架构的 LVGL 工程、SDL 仿真、IO 面板与测试；
> 对既有项目零侵入。

当前状态：**live 路径默认**——`design/*.ui.xml`（UI-MARKUP v1）→ 编译 `ui.bin` → 真实
LVGL 实时设备（`aiui live`）→ 人类在控制台输入自己的批准语 → 回执 `receipt.json` →
`aiui design approve --receipt` 冻结 → `extract`/`gen` 投影 → `lint` 审计。旧固定格式
HTML 原型（`prototype.spec.json` → `prototype.html`）保留为 **legacy 兼容/冻结样例**
（`test_examples/demo-2s`），被接受时带 `GATE_LEGACY` 警告；**不再新建 HTML 批准**。
详见 [`middleware/docs/LIVE-API.md`](middleware/docs/LIVE-API.md)、
[`middleware/docs/WORKFLOW.md`](middleware/docs/WORKFLOW.md)、
[`middleware/docs/UI-MARKUP.md`](middleware/docs/UI-MARKUP.md)。

## 为什么不是「直接让 AI 写 LVGL C」

直接写 C 是在上千 API/枚举/单位里闭眼搜索，还没有编译器/渲染器在环。aiui 的做法：

```
inputs（图/HTML/Figma/LVGL C/笔记）
  → grill（追问 + brief）
  → design/app.ui.xml（AIUI-UI-MARKUP v1；可由 evidence 草稿 design/draft.ui.xml 起步）
  → aiui live（真实 LVGL 控件树 + 热重载 + 控制台）
  → 人类在控制台 review/inspect/apply/录 trace 并输入自己的批准语
  → design/approved/receipt.json → aiui design approve --receipt
  → extract/gen：contract/IR/ui.bin 投影 → lint/gen --check
```

- **标记是设计真源（默认）**：`design/*.ui.xml` 只暴露 LVGL **9.5.0** 策展子集；
  不写 HTML/CSS/JS、不写 `rules_js`、不写自由 C；表达不了的在编译期拒绝。
- **真实 LVGL 在环**：`aiui live --sim real` 把标记编译成 `ui.bin`，由 C loader 在真实
  LVGL 9.5.0 里建控件树；属性/样式/颜色 token 改动热重载 `<100 ms`（见「性能」）。
- **批准是回执硬门禁**：`design approve` 只认 `--receipt <file>`；`--confirmation` 单独
  使用被拒绝；回执只能由人类在 live 控制台产生（`channel=live-console`），绑定
  `design/app.ui.xml` / `ui.bin` / `.aiui/live/build/aiui_live_sim` 的哈希、reviewed
  截图、trace、覆盖率、session nonce。Agent/MCP 没有 approve 入口，不能自批。
- **投影不可手改**：contract / IR / `ui.bin` / panel / 场景 / 参考图都是确定性产物，
  `aiui lint` 会检出漂移。
- **AI 工效优先**：阶段机、JSON 输出、稳定错误码（`UIxxx`/`DRAFTxxx`/`GATE_*`/`L0xx`）、
  `next_actions`、可断点续跑。

## 快速开始

环境：Python 3.10+（生成器仅标准库）；live 真实 sim 需要 gcc、CMake、SDL2、LVGL 9.5.0；
**live 路径不需要浏览器**（无头 Chrome/Edge 仅 legacy HTML 设计阶段需要）。当前机器没有
系统工具链时，仓库提供**无 root 的便携工具链**：

```bash
./middleware/tooling/scripts/bootstrap.sh          # 下载/解压到 tools/（不入库）
./middleware/tooling/scripts/bootstrap.sh --check  # 只检查
```

### 一键 live 验收（推荐先跑）

```bash
# 临时工程（复制 test_examples/ui-markup/app.ui.xml）
# -> aiui live --sim real -> 6 scenario -> inspect -> apply(含坏编辑原子回滚)
# -> 真实截图 -> 录制 trace -> 控制台 HTTP 批准 -> design approve --receipt
# -> extract / lint / gen --check / design check；断言回执哈希链与 reload ms
python3 middleware/tooling/scripts/live_smoke.py
```

脚本输出每一步结果与最终 JSON（回执/标记/ui.bin/build 哈希、reload ms）；退出码 0 =
通过。它不触碰 `test_examples/demo-2s`。需要真实工具链；缺失时退出 2 并提示
`bootstrap.sh`。CI 里同一命令由 `middleware/tooling/scripts/ci.sh` 调用。

### 在自定义项目上走 live 流程

```bash
# 0) 草稿/设计：写 design/app.ui.xml（可先由 evidence 生成 design/draft.ui.xml）
#    aiui design ingest <inputs...> 收编参考素材；brief 写 design/brief.md

# 1) 启动实时设备 + 控制台（默认 --sim auto：有标记时走真实 sim；--sim stub 仅规则模拟）
./middleware/bin/aiui live --project <dir> --sim real
# 打印 live: http://127.0.0.1:<port>/ ；人类打开该 URL 逐屏 review

# 2) agent/CLI 侧观察与编辑（可选，全部经 live 控制台 HTTP）
./middleware/bin/aiui live status   --url <url> --json
./middleware/bin/aiui live scenario --url <url> --name temp_buttons --json
./middleware/bin/aiui live inspect  --url <url> --x 138 --y 101 --json
./middleware/bin/aiui live apply    --url <url> --ops '[{"op":"set-attr","node":"btn_plus","name":"text","value":"Add"}]' --json
./middleware/bin/aiui live shot     --url <url> --name home_idle --screen home --json

# 3) 人类在控制台输入自己的批准语并点 Approve（写 design/approved/receipt.json）
#    —— 只能人类做；agent 不得 POST /api/approve，也不得伪造回执

# 4) agent 只冻结回执（--confirmation 单独使用必失败）
./middleware/bin/aiui design approve --project <dir> \
  --receipt design/approved/receipt.json --json

# 5) 投影 + 门禁
./middleware/bin/aiui extract --project <dir> --json
./middleware/bin/aiui lint    --project <dir> --json
./middleware/bin/aiui gen     --project <dir> --check --json
./middleware/bin/aiui design check --project <dir> --json
```

> 场景从**当前状态**执行：先跑 scenario 再手动点/录制 trace；手动交互后重跑
> `temp_buttons` 这类基于初始值的场景会失败（暂无 reset 端点，见「已知缺口」）。

重跑/迁移提示：改了 `design/app.ui.xml` 后旧回执失效，先
`aiui design reopen --project <dir> --reason "..."`，再重走 live review/回执。

### legacy HTML 路径（仅兼容）：`test_examples/demo-2s`

`demo-2s` 是**冻结的 legacy HTML 样例**（资产/字体迁移风险，不做标记化迁移）；它的
approval 仍按旧 HTML/spec/shot 哈希校验，`lint`（`L009`）/`gen --check`/`design check`/
`extract` 会带 `GATE_LEGACY` 警告。不要新建 legacy HTML 批准，不要手改
`design/approved/*` 或投影；生成物只经 CLI 更新。

```bash
# 看已批准样例的状态（legacy demo，不是 live 默认路径）
./middleware/bin/aiui status --project test_examples/demo-2s --json
./middleware/bin/aiui doctor --project test_examples/demo-2s
# 旧 HTML 原型预览/门禁（浏览器必需）
./middleware/bin/aiui design serve --project test_examples/demo-2s
./middleware/bin/aiui design check --project test_examples/demo-2s --json
# 生成 C 工程并跑完整回归（legacy 生成 C 路径）
./middleware/bin/aiui gen   --project test_examples/demo-2s --json
./middleware/bin/aiui lint  --project test_examples/demo-2s --json
./middleware/bin/aiui build --project test_examples/demo-2s --json
./middleware/bin/aiui test  --project test_examples/demo-2s --json
./middleware/bin/aiui verify --project test_examples/demo-2s --json
./middleware/bin/aiui acceptance package --project test_examples/demo-2s --json
test_examples/demo-2s/acceptance/demo-2s/run.sh
```

`aiui verify` 的报告在 `.aiui/reports/verify-*/report.html`；每个屏幕都有
reference / current / heatmap 三联图。没有浏览器时 legacy `design shot/check --render`
不可用（live 路径不受影响）；`doctor` 会给出安装提示。

## 命令

### live（默认路径）

| 命令 | 作用 |
|---|---|
| `aiui live` | 启动实时会话 + 控制台（`--sim auto/real/stub`；默认 loopback；`--port 0` 随机） |
| `aiui live status` | 会话、哈希、reload、sim 状态（`GET /api/status`） |
| `aiui live send` | `cmd`/`event`/`tap`/`set`/`state`/`screen` |
| `aiui live scenario` | 跑命名场景 / 内联 steps / `--record start|stop --save` 录 trace |
| `aiui live inspect` | 点选控件 → id/type/rect/props/style/events/`source`（file:line:column） |
| `aiui live apply` | 结构化 ops 原子编辑 + 热重载（`set-attr`/`set-token`/…；失败标记不变） |
| `aiui live shot` | 保存真实 LVGL 帧到 `design/shots/`（含 reviewed index） |
| `aiui design approve --receipt <file>` | 校验并冻结人类回执（唯一批准入口；`--dry-run` 只检查） |
| `aiui design reopen` | 撤销批准/回执失效（改设计后） |
| `aiui extract` / `aiui gen [--check]` | live 投影：contract / IR / `ui.bin`；`gen --check` 比对哈希 |
| `aiui lint` | 回执/投影/审计/手改检查（`L001`–`L012`、`L020`–`L027`、`L009`/`GATE_LEGACY`） |
| `aiui status` / `doctor` | 阶段/门禁/下一步；环境与项目健康 |

### legacy HTML / 生成 C（兼容）

| 命令 | 作用 |
|---|---|
| `aiui design new` / `ingest` | 旧 HTML 原型 spec/brief/evidence |
| `aiui design build` / `serve` / `shot` / `preview` | 旧固定格式 HTML 构建/预览/截图（浏览器） |
| `aiui design check [--render]` | 旧 HTML 门禁（legacy 项目带 `GATE_LEGACY` 警告）；live 项目自动走 live 检查 |
| `aiui gen [--plan/--adopt/--new]` | 旧路径：投影 + C 工程 + manifest；live 路径：幂等打包 |
| `aiui build` / `test` / `verify` | 生成 C 工程编译/测试/像素/结构/性能/泄漏门禁 |
| `aiui perf` / `size` / `sim` / `panel` | 堆/帧耗时、section 体积、SDL 仿真、Web 开发面板 |
| `aiui acceptance package/status/accept/reject` | 最终人类验收包（依赖 verify 绿；当前仅 legacy 生成 C） |

### 通用

| 命令 | 作用 |
|---|---|
| `aiui import lvgl-c/ref/figma` | IDE C / 参考素材 / Figma 导入（`ui_draft` 草稿的 evidence 来源） |
| `aiui install` / `fetch-lvgl` / `init` | 组件分发 / 拉取 LVGL / 脚手架 |
| `aiui mcp-manifest` | 输出 MCP 工具定义（28 个工具） |

所有命令支持 `--json`（`serve`/`live` 后台模式等除外）；错误结构见
[`middleware/docs/WORKFLOW.md`](middleware/docs/WORKFLOW.md) §6。

## MCP

```json
{
  "mcpServers": {
    "aiui": {
      "command": "python3",
      "args": ["<component-root>/middleware/tooling/mcp/server.py"],
      "env": {
        "AIUI_PROJECT": "<your-project>",
        "AIUI_LIVE_URL": "http://127.0.0.1:8787"
      }
    }
  }
}
```

**28 个工具**：21 个 CLI 工具 + `aiui_design_request_approval` + 6 个 `aiui_live_*`
（`status`/`send`/`shot`/`scenario`/`inspect`/`apply`，代理到已运行的 `aiui live`）。
**没有 `aiui_design_approve`**：`aiui_design_request_approval` 只探测会话并返回
`console_url`（不写状态、不批准）；批准只能由人类在控制台输入短语完成。详见
[`middleware/tooling/mcp/README.md`](middleware/tooling/mcp/README.md)。

## 仓库结构

```
middleware/                    组件（版本化）
  include/ src/ cmake/         C 运行时 SDK + ui_data loader（UI-BIN v1）
  bin/aiui                     CLI 启动器（零安装）
  generator/                   Python 生成器
    aiui/ui_markup.py          标记前端（A）：解析/校验/规范 IR
    aiui/ui_bin.py             运行时二进制（B）：IR -> ui.bin
    aiui/ui_draft.py           evidence -> design/draft.ui.xml 草稿（H，DRAFTxxx）
    aiui/live.py               live 沙盒：A/B -> 沙盒 C -> 真实 SDL/LVGL sim + 热重载（D）
    aiui/live_api.py           LIVE-API v1 控制台 + 可注入会话（E）
    aiui/inspect.py            点选命中 + 原子标记回写 ops（F）
    aiui/receipt.py            人类回执/构建一致性/静态审计/ledger（I）
    aiui/proto/                legacy HTML 固定运行时与投影（PROTO-SPEC）
    aiui/{design,gen,extract,lint,codegen,verify,...}.py  legacy/生成/审计
  skills/                      Agent 工作流：workflow / grill / prototype / approve / import / ...
  tooling/                     engine（SDL/LVGL 宿主）、vision、devpanel、mcp、scripts
    scripts/{ci,live_smoke,bench_live,gen_lvgl_vocab,verify,bootstrap}.sh|py
  docs/                        LIVE-API / UI-MARKUP / UI-BIN / WORKFLOW / PROTO-SPEC(legacy) / ...
  tests/                       C 自检 + python/ 单测与 fixtures
test_examples/                 示例与测试素材
  ui-markup/                   live 验收 fixture（app.ui.xml + drafts/ 草稿样例）
  demo-2s/                     冻结的 legacy HTML 样例（2 屏、6 scenario、3 张参考图）
  html/                        外部 HTML 测试素材（不是固定格式原型）
tools/                         本地安装的宿主工具链（内容不入库；README/requirements 入库）
.github/workflows/ci.yml       GitHub Actions 适配层（检查逻辑在 middleware/tooling/scripts/ci.sh）
acceptance/                    人类验收包输出（生成物，不入库）
```

## 示例

### `test_examples/ui-markup` — live 验收 fixture

`app.ui.xml` 是 UI-MARKUP v1 一致性输入（240×240，2 屏、6 scenario、3 张 shot、主题
token、subject/command/event、flex、label/slider/button/switch、bind/event、rules/nav）。
`live_smoke.py` 把它复制进临时工程并跑完整 live 回执链；`drafts/` 是 `ui_draft` 的
evidence→草稿样例（`DRAFTxxx` 断言）。fixture 本身不提交二进制/截图/回执。

### `test_examples/demo-2s` — 冻结的 legacy HTML 样例

480×480 英文温控 demo：2 屏（home/settings）、图标脚本生成（CC0）、字体 Noto Sans
Latin（OFL-1.1）、6 个 scenario、3 张参考截图 + `approval.json`。它演示的是 legacy
闭环：HTML 批准 → contract/IR/C 工程 → LVGL 480×480 帧（差异约 1.9%/2.0%/3.3%，
结构 F1=1.0）→ 测试与泄漏门禁。**保持 legacy/frozen**：迁移到 UI-MARKUP 需要资产/
字体处理，风险高，列为已知缺口；live 验收用 `test_examples/ui-markup`。

## 测试与 CI

```bash
python3 -m unittest discover -s middleware/tests/python -v              # 默认套件（含 test_gate 非 real-sim）
AIUI_TEST_TOOLCHAIN=1 python3 -m unittest discover -s middleware/tests/python -v  # 含真实沙盒 sim 的 gated 套件
AIUI_TEST_BROWSER=1 python3 -m unittest discover -s middleware/tests/python -v    # 可选：真实浏览器（legacy）
python3 -m middleware.tooling.vision.cli selftest
python3 middleware/tooling/scripts/live_smoke.py        # live 验收 smoke（真实 sim，~30s）
python3 middleware/tooling/scripts/bench_live.py        # 可复现性能基准
make -C middleware test                                  # C 运行时核心（需要 C 工具链）
make -C middleware freestanding                          # 证明 core 无 libc/OS 依赖
./middleware/tooling/scripts/ci.sh                       # 组件 CI 门禁（含 vocab --check、live smoke、legacy demo 回归）
```

当前结果：默认套件 **299 tests OK（13 skipped）**；`AIUI_TEST_TOOLCHAIN=1` 套件
**299 tests OK（1 skipped）**（约 113 s）；`live_smoke.py` 通过；demo-2s `lint`/`gen --check`
绿（带 `GATE_LEGACY` 警告）。CI 的归属与两层结构见 [`middleware/docs/CI.md`](middleware/docs/CI.md)。

## 性能（live 热重载）

`middleware/tooling/scripts/bench_live.py`（临时工程 = `test_examples/ui-markup/app.ui.xml`，
真实 SDL/LVGL sim，`--samples 9`；本机两次实测）：

| 指标 | 数值 |
|---|---|
| 冷启动（沙盒 C 编译 + sim 启动） | **13.2–13.6 s**（首次；gated `test_live` 14.7–16.5 s；重复启动更快） |
| 宿主编译 A+B（`compile_markup` + `ui_bin.serialize`，中位数） | **3.4 ms**（A 3.04–3.06 ms + B 0.34–0.35 ms） |
| 属性/样式/颜色 token 编辑 → 热重载（`reload.last_ms`，各 9 次） | **中位数 18–20 ms，最大 23–28 ms**（两次样本：15/17/20/23/22/20/17/28/15 与 20/22/20/23/17/15/18/15/18；墙钟中位数 18.2–20.8 ms） |
| 契约/schema 编辑（如 `max="30"→"35"`）→ 重建沙盒 C + 重启 sim | **1.11–1.16 s**（状态回放保留） |

验收目标 `<100 ms`；`test_live.py` 在 gated 套件中另测中位 18–21 ms / 最大 23 ms（D 的
早期记录为 19.5 ms 中位）。live smoke 的 3 次 apply 实测约 13–18 ms（本机）。宿主解析/
序列化只占 ~3.4 ms，热重载成本主要在 C 侧重载/重建屏。

## 设计决策

- **LVGL 9.5.0**：最新稳定 9.6.0，次新稳定 9.5.0；9.5 的 subject 仍是值类型，迁移成本最低。
- **标记优先，HTML legacy**：声明式 `design/*.ui.xml` 暴露 LVGL 9.5.0 策展子集；不允许
  HTML/CSS/JS、`rules_js` 或自由 C。固定格式 HTML 仅保留旧项目兼容与冻结样例。
- **批准是回执门禁**：`design approve --receipt` 只冻结人类在控制台产生的回执；
  `--confirmation` 单独使用被拒绝；无 CLI/MCP 自批路径。回执不是密码学签名——防
  「顺手/疏忽/Agent 自批」并留下可审计 trace + ledger；本机恶意进程不在范围内。
- **投影不可手改**：contract/IR/`ui.bin`/panel/scenarios/reference 由批准设计确定性生成；
  `lint` 检出漂移与手改。
- **`test_examples/html/` 不是原型格式**：它是外部 HTML 输入的测试素材。
- **工具链 Python 标准库**：生成器无第三方 Python 依赖；Node 仅字体转换可选；浏览器仅
  legacy 设计阶段需要。

## 文档与技能

- [`middleware/docs/UI-MARKUP.md`](middleware/docs/UI-MARKUP.md)：AIUI-UI-MARKUP v1（默认设计真源）+ `ui_draft`/`DRAFTxxx`。
- [`middleware/docs/UI-BIN.md`](middleware/docs/UI-BIN.md)：运行时 UI 二进制格式；live 沙盒路径与边界。
- [`middleware/docs/LIVE-API.md`](middleware/docs/LIVE-API.md)：`aiui live` 契约（端点、ops、回执、会话/trace、失败语义、安全与已知限制）。
- [`middleware/docs/PROTO-SPEC.md`](middleware/docs/PROTO-SPEC.md)：HTML-PROTO v1（**legacy** 兼容路径）。
- [`middleware/docs/WORKFLOW.md`](middleware/docs/WORKFLOW.md)：阶段机、门禁（回执/构建链/审计/legacy）、投影、边界。
- [`middleware/docs/ACCEPTANCE.md`](middleware/docs/ACCEPTANCE.md)：最终人类验收包（legacy 生成 C）。
- [`middleware/docs/REPO-LAYOUT.md`](middleware/docs/REPO-LAYOUT.md)：三棵树与工具边界。
- [`middleware/docs/CI.md`](middleware/docs/CI.md)：组件 CI 的归属、脚本与本地复跑。
- [`middleware/tooling/mcp/README.md`](middleware/tooling/mcp/README.md)：28 个 MCP 工具、无 approve、request_approval URL。
- [`middleware/skills/aiui-workflow/SKILL.md`](middleware/skills/aiui-workflow/SKILL.md) 及同目录其它 skill（live-first）。
- [`middleware/docs/THIRD_PARTY.md`](middleware/docs/THIRD_PARTY.md)：字体/图标许可。

## 已知缺口与下一步

- **固件 C codegen from markup 未实现**：live 路径目前投影到 contract/IR/`ui.bin`，
  `next = firmware codegen pending`；`build/test/verify/acceptance package` 仍只服务
  legacy HTML 生成 C 路径。
- **demo-2s 未迁移到 UI-MARKUP**：保持 legacy/frozen；下一步是单独迁移资产/字体与
  `build`/`verify` 的 data-driven 等价物，而不是在本次改动里冒险。
- **live 沙盒不含图片/外部字体**：真实 sim 用内置 Montserrat（14/28 最近档），
  不加载图片/自定义字体；`ui.bin` 的 ASSETS 段与字体 resolver 已定义，沙盒的素材/
  字体加载是后续工作。
- **场景从当前状态执行**：没有 reset 端点；规则是「先跑 scenario，再手动交互/录
  trace」，或在重跑前用 `cmd`/`event`/`state` 恢复初始值；后续可加 `POST /api/reset`。
- **live 无像素/结构/泄漏 verify 门禁**：`verify` 的参考图对比仍基于 legacy 生成 C 的
  `SCREEN/STATE/SNAP`；live 路径以真实帧 + 回执 + 覆盖率/审计为证据。
- **回执非密码学签名**：本机恶意进程可伪造 `design/approved/*` 与 ledger；范围外。
- **回执 TTL/会话**：默认 30 分钟（`--receipt-timeout`；CLI 校验 `AIUI_RECEIPT_TTL_MINUTES`）；
  过期后重开 live 会话。
- 其他后续：真机 UART/TCP 传输桥、CJK 字体、Figma REST、LVGL C 运行时内省、Windows/
  9.3/9.6 矩阵；`verify` 的 ASAN/fuzz。
