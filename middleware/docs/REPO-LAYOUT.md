# 仓库布局与工具边界

## 三棵树

### `middleware/` — 组件本体（版本化）

- `include/`、`src/`、`cmake/`、`CMakeLists.txt`、`Makefile`：C 运行时 SDK
  （aiui core / port_host / port_bare / lvgl_view）。
- `bin/`：`aiui` / `aiui.cmd` 零安装启动器。
- `generator/`：Python 生成器（`aiui/`、`gen_contract.py`、`pyproject.toml`），
  负责标记编译、二进制序列化、live 沙盒/控制台、回执门禁、legacy HTML 原型、投影、
  C 生成、lint、验收打包。
  - `aiui/ui_markup.py`（A：标记前端/校验/规范 IR）、`aiui/ui_bin.py`（B：`ui.bin`）、
    `aiui/ui_vocab.py` + `aiui/lvgl95_vocab.json`（9.5.0 词汇表/映射）；
  - `aiui/ui_data.h`（在 `include/aiui/`）+ `src/ui_data.c`：运行时 UI 数据 loader ABI/实现；
  - `aiui/live.py`（D：沙盒 A/B→C→真实 SDL/LVGL sim + 热重载）、`aiui/live_api.py`
    （E：LIVE-API v1 控制台/会话）、`aiui/inspect.py`（F：点选 + 原子标记回写）、
    `aiui/ui_draft.py`（H：evidence→`design/draft.ui.xml`）、`aiui/receipt.py`
    （I：回执/构建一致性/静态审计/ledger）；
  - legacy：`aiui/proto.py`、`aiui/proto/`、`design.py`、`codegen.py`、`verify.py`、
    `acceptance.py` 等。
- `skills/`：Agent 工作流（workflow / grill / prototype / approve / import /
  codegen / acceptance / incremental / visual-loop / perf / port）。
- `tooling/`：组件自带开发工具。
  - `engine/`：SDL/LVGL 仿真宿主、端口、原生 review 程序。
  - `vision/`：PNG 比较/热力图/HTML 渲染。
  - `devpanel/`：**开发调试用** Web IO 面板（不是人类验收交付物）。
  - `mcp/`：MCP stdio server。
  - `scripts/`：`bootstrap.sh`（本地工具链）、`verify.sh`（本地全量验证）、
    `ci.sh`（组件 CI 门禁的本地可执行定义）、`gen_lvgl_vocab.py`
    （从 pinned 9.5.0 源码生成 `aiui/lvgl95_vocab.json`）、`live_smoke.py`
    （真实 sim 回执链 smoke）、`bench_live.py`（冷启动/热重载/schema 重建基准）。
- `docs/`：`UI-MARKUP` / `UI-BIN` / `LIVE-API`（live 默认路径）/ `WORKFLOW` /
  `ACCEPTANCE` / `INCREMENTAL` / `ARCHITECTURE` / `THIRD_PARTY` / `REPO-LAYOUT` / `CI` /
  `PROTO-SPEC`（legacy HTML）。
- `tests/`：C 自检（`test_protocol.c`、`test_bus.c`）+ `tests/python/` 单测与
  `tests/python/fixtures/lvgl-c/` 导入样例。

### `test_examples/` — 示例与测试素材（版本化）

- `ui-markup/`：live 验收 fixture（`app.ui.xml`；`drafts/` 为 evidence→草稿样例）；
  `live_smoke.py` 在临时工程里用它跑完整回执链。不提交二进制/截图/回执。
- `demo-2s/`：**冻结的 legacy HTML 样例**（2 屏、6 scenario、3 张参考图、旧
  `approval.json`）；`lint`/`gen --check` 带 `GATE_LEGACY` 警告。不做 UI-MARKUP 迁移。
- `html/`：外部 HTML 测试素材，**不是**固定格式原型；后续作为 HTML 导入样本。

### `tools/` — 本地宿主工具链（内容不入库）

- 只有 `README.md` 与 `requirements.txt` 入库；`bin/`、`sysroot/`、`opt/`、
  `npm/`、`dl/`、`debs/` 等由 `middleware/tooling/scripts/bootstrap.sh` 安装，
  永不提交。
- C 构建需要的 gcc/CMake/SDL2/LVGL 都在这里；组件代码通过
  `COMPONENT_ROOT/tools/...` 查找。

## 根目录与平台文件

- `.github/workflows/ci.yml`：GitHub Actions 适配层。GitHub 只读取这个路径，
  因此无法移入 `middleware/`；实际检查逻辑在
  `middleware/tooling/scripts/ci.sh`，说明见 `middleware/docs/CI.md`。
- `README.md`、`AGENTS.md`、`.gitignore`、`.gitattributes`：仓库入口与 Git 配置。
- 生成物 `acceptance/`（人类验收包）不入库。

## 安装到项目后的布局

`aiui install` 把 `middleware/` 复制到 `<project>/.aiui/component/middleware/`：

```text
.aiui/component/
  README.md  AGENTS.md
  middleware/            # 与仓库内 middleware/ 同构
  tools/README.md        # 工具说明（实际工具由 bootstrap 安装）
  tools/requirements.txt
```

启动器位于 `.aiui/component/middleware/bin/aiui`。

## 人类验收（验收包）

- `acceptance/<project>/`：由 `aiui acceptance package` 生成，**不入库**。
- `review`：单窗口原生程序（设备 + 按交互生成的 IO 面板）。
- `report.html`：人类报告。
- `acceptance.json`：人类 Accept/Reject。

## 运行时/生成物

- `middleware/`：C SDK（M/V/P、bus、scenario、lvgl_view、ui_data loader）。
- live 项目：`design/app.ui.xml`、`design/traces/`、`design/shots/`（真实帧）、
  `design/approved/{app.ui.xml, ui.bin, receipt.json, approval.json}`、
  `.aiui/live/{ui.bin, ui.ir.json, contract/, app/, sim/, build/aiui_live_sim}`（沙盒，
  不手改）、`.aiui/receipt_ledger.json`、投影 `contract/`、`ui/ui.ir.json`、`ui/ui.bin`。
- legacy 生成项目：`contract/`、`ui/`、`app/`、`sim/`、`tests/`、`panel/`、`reference/`。
- `test_examples/demo-2s/`：冻结 legacy 回归样例（已批准/生成/验证）。
- `test_examples/ui-markup/`：live 验收 fixture；`live_smoke.py`/`bench_live.py` 在
  临时目录运行，不改仓库 fixture。

## 约定

- 生成文件带 `@generated` banner；不要手改，用 `--adopt`/`--force`/`--new`。
- live：`design/approved/*`、`receipt_ledger.json`、`ui.bin`、沙盒产物都不手改；
  批准只能由人类在控制台完成，agent 只 `design approve --receipt`。
- 人类验收只依赖 `run.sh` + `report.html`（legacy 生成 C）；开发面板不参与验收。
- `test_examples/html/` 是外部素材，不属于固定格式原型，不纳入生成流程。
- 修改 CI：先改 `middleware/tooling/scripts/ci.sh`，再同步 YAML 的环境依赖，
  并更新 `middleware/docs/CI.md`。
