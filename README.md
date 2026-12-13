# aiui — 面向 AI 编程的 LVGL MVP 组件

> 目标：把「参考图 / 网页 / Figma / LVGL IDE 导出 / 既有工程」变成**用户先满意的 HTML 原型**，
> 再投影成 MVP 架构的 LVGL 工程、SDL 仿真、IO 面板与测试；对既有项目零侵入。

当前状态：**设计闭环 + 生成/验证闭环 + 原生人类验收 + 增量生成**。内置 fixture 可以
生成 C、编译 SDL 仿真器与测试、跑像素热力图/结构 F1/性能/泄漏门禁，并打出
“单窗口设备 + 按交互生成的 IO 面板 + 人类报告”的验收包。后续主要是真机传输桥、
CJK 字体与更多导入器。详见 [`docs/STATUS.md`](docs/STATUS.md)、
[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)、[`docs/INCREMENTAL.md`](docs/INCREMENTAL.md)。

## 为什么不是「直接让 AI 写 LVGL C」

直接写 C 是在上千 API/枚举/单位里闭眼搜索，还没有编译器/渲染器在环。aiui 的做法：

```
inputs → grill（追问）→ prototype.spec.json → prototype.html（固定格式 + IO 面板）
       → 用户明确批准（哈希锁定）→ contract/IR/panel/scenarios → 生成/验证
```

- **HTML 是设计真源**：能表达 = LVGL 能实现；表达不了，校验器直接拒绝。
- **批准是硬门禁**：`aiui gen` 只认 `design/approved/` 的哈希；spec 改了必须重批。
- **投影不可手改**：contract/IR/panel/场景/参考图都是确定性产物，`aiui lint` 会检出漂移。
- **AI 工效优先**：阶段机、JSON 输出、稳定错误码、`next_actions`、可断点续跑。

## 快速开始

环境：Python 3.10+；设计阶段需要 Chrome/Edge/Chromium；构建需要 C 编译器、CMake 与
SDL2。当前机器没有系统工具链，仓库提供**无 root 的便携工具链**：

```bash
./tools/scripts/bootstrap.sh          # 下载/解压到 .tools/（不入库）
./tools/scripts/bootstrap.sh --check  # 只检查
```

```bash
# 1) 环境检查
./bin/aiui doctor

# 2) 看已批准样例的状态（这是仓库内置的验收 fixture）
./bin/aiui status --project fixtures/demo-2s --json

# 3) 在浏览器里打开原型（自带设计期 IO 面板）
./bin/aiui design serve --project fixtures/demo-2s

# 4) 重算门禁（已批准 fixture 不重渲染；改设计时才用 --render）
./bin/aiui design check --project fixtures/demo-2s --json

# 4b) 像素热力图（参考 vs 当前；diff / overlay / side-by-side）
python3 -m tools.vision.cli heatmap \
  fixtures/demo-2s/design/shots/home_idle.png \
  fixtures/demo-2s/design/shots/home_warm.png \
  --out .tmp/heat.png --mode overlay

# 5) 从批准原型投影 + 生成 C 工程
./bin/aiui gen --project fixtures/demo-2s --json
./bin/aiui lint --project fixtures/demo-2s --json

# 6) 编译、跑 C 测试、全量 verify（像素热力图/结构 F1/性能/泄漏）
./bin/aiui build --project fixtures/demo-2s --json
./bin/aiui test  --project fixtures/demo-2s --json
./bin/aiui verify --project fixtures/demo-2s --json

# 7) 生成人类验收包（原生 review + report.html）
./bin/aiui acceptance package --project fixtures/demo-2s --json
fixtures/demo-2s/acceptance/demo-2s/run.sh

# 8) 开发调试 Web 面板（不是人类验收交付物）
./bin/aiui panel --project fixtures/demo-2s
```

`aiui verify` 的报告在 `.aiui/reports/verify-*/report.html`；每个屏幕都有
reference / current / heatmap 三联图。

要体验「改设计 → 审批失效」：

```bash
./bin/aiui design reopen --project fixtures/demo-2s --reason "try an edit"
# 改 design/prototype.spec.json，然后
./bin/aiui design build --project fixtures/demo-2s
./bin/aiui design shot --project fixtures/demo-2s
./bin/aiui design approve --project fixtures/demo-2s \
  --by you --confirmation "<用户的明确原话>"
```

没有浏览器时，`doctor` 会给出安装提示；截图与 scenario 自测属于设计阶段的必需能力。

## 命令

| 命令 | 作用 |
|---|---|
| `aiui doctor` | 环境 + 项目健康 |
| `aiui status` | 阶段、门禁、待答问题、下一步 |
| `aiui design new` | 新建 spec/brief/evidence |
| `aiui design ingest` | 收编图片/HTML/LVGL C/笔记 |
| `aiui design build` | 校验并构建自包含 HTML |
| `aiui design serve` | 本地预览 + 自动刷新 |
| `aiui design shot` | 精确尺寸参考截图（CDP，等字体就绪） |
| `aiui design preview` | 单屏/单状态截图 |
| `aiui design check --render` | 全门禁 + 截图 + scenario |
| `aiui design approve` | 冻结批准（需要用户原话） |
| `aiui design reopen` | 撤销批准 |
| `aiui gen [--check]` | 投影 + C 工程 + manifest |
| `aiui build` | 编译 `build/sim_sdl` 与测试 |
| `aiui test` | 跑契约/UI/场景 C 测试 |
| `aiui verify` | 构建+测试+像素+结构+性能+泄漏门禁 |
| `aiui perf` / `size` | 堆/帧耗时；section 体积 |
| `aiui sim` / `panel` | 启动 SDL 仿真器 / Web 开发面板 |
| `aiui acceptance package` | 原生 review + 人类报告 + Accept/Reject |
| `aiui acceptance status/accept/reject` | 读取/记录人类最终验收 |
| `aiui gen --plan/--adopt/--new` | 增量生成计划/冲突处理 |
| `aiui import lvgl-c` | IDE 导出 C → spec 草稿 |
| `aiui install` / `fetch-lvgl` / `init` | 组件分发与工程脚手架 |
| `aiui lint` | 手改/漂移/分层检查 |
| `aiui mcp-manifest` | 输出 MCP 工具定义 |

所有命令支持 `--json`（`serve` 除外）；错误结构见 [`docs/WORKFLOW.md`](docs/WORKFLOW.md) §6。

### MCP

```json
{
  "mcpServers": {
    "aiui": {
      "command": "python3",
      "args": ["<component-root>/tools/mcp/server.py"],
      "env": { "AIUI_PROJECT": "<your-project>" }
    }
  }
}
```

22 个工具覆盖设计、导入、生成（含 `gen --plan`）、构建、测试、验证、性能/体积、
人类验收包/决定；`aiui_design_approve` 强制要求 `user_confirmed=true` 与用户原话。
详见 [`tools/mcp/README.md`](tools/mcp/README.md)。

## 仓库结构

```
middleware/        运行时 SDK（aiui core / port_host / port_bare / lvgl_view）
generator/         Python 生成器：spec 校验、固定 HTML 运行时、CDP 截图、投影、lint
  aiui/proto/      固定格式原型运行时（template.html / runtime.js / runtime.css）
tools/             SDL 引擎、原生 review、像素/热力图、devpanel、MCP、脚本
  engine/review/   人类验收单窗口程序
  devpanel/        开发调试 Web 面板（非验收）
skills/            Agent 工作流：workflow / grill / prototype / approve / import /
                   codegen / acceptance / incremental / visual-loop / perf / port
fixtures/demo-2s/  内置验收样例（2 屏、6 scenario、3 张参考图、已批准的 prototype）
docs/              PROTO-SPEC / WORKFLOW / ACCEPTANCE / INCREMENTAL / REPO-LAYOUT
tests/generator/   设计/生成/导入/增量/MCP 单测；tests/fixtures 导入样例
acceptance/        人类验收包输出（生成物，不入库）
html/              用户准备的外部 HTML 测试素材（不是固定格式原型）
```

## 内置 fixture

`fixtures/demo-2s` 是一个 480×480 英文温控 demo：

- 2 屏（home / settings），图标由脚本生成（CC0），字体 Noto Sans Latin（OFL-1.1）；
- 交互：+/− 调温、滑杆、设置页亮度、儿童锁、外部温度事件；
- 6 个 scenario 在 HTML 运行时与 `design check` 中执行；
- 3 张参考截图 + 完整 approval.json（spec/html/每张图的 sha256）。

它演示的不只是页面，而是**整条闭环**：HTML 批准 → contract/IR/C 工程 →
LVGL 480×480 帧（与参考图差异约 1.9%/2.0%/3.3%，结构 F1=1.0）→ 测试与泄漏门禁。

## 测试

```bash
python3 -m unittest discover -s tests/generator -v
AIUI_TEST_BROWSER=1 python3 -m unittest discover -s tests/generator -v  # 含真实浏览器
python3 -m tools.vision.cli selftest
make -C middleware test          # 运行时核心（需要 C 工具链）
make -C middleware freestanding  # 证明 core 无 libc/OS 依赖
```

## 设计决策

- **LVGL 9.5.0**：最新稳定 9.6.0，次新稳定 9.5.0；9.5 的 subject 仍是值类型，迁移成本最低。
- **固定格式 HTML，而不是自由网页**：样式词汇 = LVGL 子集；固定运行时版本化；AI 只改 spec。
- **用户批准不可绕过**：CLI/MCP 都校验 approval 哈希；没有自动批准。
- **投影不可手改**：contract/IR/panel/scenarios/reference 由批准原型确定性生成。
- **`html/` 不是原型格式**：它是后续「外部 HTML 输入」的测试素材；固定格式由
  `prototype.spec.json` 构建。
- **工具链 Python 标准库**：设计阶段无第三方 Python 依赖；Node 仅未来字体转换可选。

## 文档与技能

- [`docs/PROTO-SPEC.md`](docs/PROTO-SPEC.md)：HTML-PROTO v1、控件/绑定/规则/错误码。
- [`docs/WORKFLOW.md`](docs/WORKFLOW.md)：阶段机、门禁、投影、当前实现边界。
- [`skills/aiui-workflow/SKILL.md`](skills/aiui-workflow/SKILL.md) 及同目录其它 skill。
- [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md)：字体/图标许可。

## 路线图

- **P0-A（已完成）**：固定 HTML 原型、CDP 截图、scenario 自测、批准门禁、投影、lint、
  MCP server、fixture。
- **P0-B（已完成）**：C 屏幕/绑定/sim_app/tests/CMake 生成；SDL 构建；热力图/结构 F1；
  性能/堆/泄漏门禁；Web IO 面板；便携工具链。
- **P1（进行中）**：源码级 LVGL C 导入、Figma REST 转换器、ASAN/fuzz、原生验收、
  稳定 ID/增量生成已可用；真机 UART/TCP、CJK 字体、运行时内省仍在后续。
- **P2（后续）**：原生 IDE 工程文件、Windows/9.3/9.6 矩阵、更细的面板/测试拆分。
