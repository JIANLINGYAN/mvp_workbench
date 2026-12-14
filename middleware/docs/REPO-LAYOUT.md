# 仓库布局与工具边界

## 三棵树

### `middleware/` — 组件本体（版本化）

- `include/`、`src/`、`cmake/`、`CMakeLists.txt`、`Makefile`：C 运行时 SDK
  （aiui core / port_host / port_bare / lvgl_view）。
- `bin/`：`aiui` / `aiui.cmd` 零安装启动器。
- `generator/`：Python 生成器（`aiui/`、`gen_contract.py`、`pyproject.toml`），
  负责 spec 校验、固定 HTML 运行时、CDP 截图、投影、C 生成、lint、验收打包。
  - `aiui/ui_vocab.py` + `aiui/lvgl95_vocab.json`：UI-MARKUP 的 9.5.0 词汇表/映射；
  - `aiui/ui_data.h`（在 `include/aiui/`）：运行时 UI 数据 loader ABI。
- `skills/`：Agent 工作流（workflow / grill / prototype / approve / import /
  codegen / acceptance / incremental / visual-loop / perf / port）。
- `tooling/`：组件自带开发工具。
  - `engine/`：SDL/LVGL 仿真宿主、端口、原生 review 程序。
  - `vision/`：PNG 比较/热力图/HTML 渲染。
  - `devpanel/`：**开发调试用** Web IO 面板（不是人类验收交付物）。
  - `mcp/`：MCP stdio server。
  - `scripts/`：`bootstrap.sh`（本地工具链）、`verify.sh`（本地全量验证）、
    `ci.sh`（组件 CI 门禁的本地可执行定义）、`gen_lvgl_vocab.py`
    （从 pinned 9.5.0 源码生成 `aiui/lvgl95_vocab.json`）。
- `docs/`：`PROTO-SPEC`（legacy HTML）/ `UI-MARKUP` / `UI-BIN` / `LIVE-API` /
  `WORKFLOW` / `ACCEPTANCE` / `INCREMENTAL` / `ARCHITECTURE` / `THIRD_PARTY` /
  `REPO-LAYOUT` / `CI`。
- `tests/`：C 自检（`test_protocol.c`、`test_bus.c`）+ `tests/python/` 单测与
  `tests/python/fixtures/lvgl-c/` 导入样例。

### `test_examples/` — 示例与测试素材（版本化）

- `demo-2s/`：内置验收样例（2 屏、6 scenario、3 张参考图、已批准的 prototype）。
- `ui-markup/`：UI-MARKUP v1 一致性 fixture，供标记前端/二进制/loader/控制台并行开发。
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

- `middleware/`：C SDK（M/V/P、bus、scenario、lvgl_view）。
- 生成项目：`contract/`、`ui/`、`app/`、`sim/`、`tests/`、`panel/`、`reference/`。
- `test_examples/demo-2s/`：已批准/生成/验证的回归样例。

## 约定

- 生成文件带 `@generated` banner；不要手改，用 `--adopt`/`--force`/`--new`。
- 人类验收只依赖 `run.sh` + `report.html`；开发面板不参与验收。
- `test_examples/html/` 是外部素材，不属于固定格式原型，不纳入生成流程。
- 修改 CI：先改 `middleware/tooling/scripts/ci.sh`，再同步 YAML 的环境依赖，
  并更新 `middleware/docs/CI.md`。
