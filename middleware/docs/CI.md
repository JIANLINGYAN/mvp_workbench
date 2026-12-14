# CI（组件回归门禁）

## 归属

CI 是**组件仓库的回归门禁**，不是某个 agent 的私有工具。它验证 `middleware/` 的
生成器/标记/live/回执门禁/视觉工具、live 验收 smoke（真实沙盒 sim + 人类回执链），
以及 `test_examples/demo-2s`（冻结 legacy HTML 样例）的生成/构建/测试/verify 闭环。

## 为什么 YAML 留在根目录

GitHub Actions 只读取仓库根目录的 `.github/workflows/`，因此该文件无法移入
`middleware/`。根目录的 YAML 只做平台适配，不承载检查逻辑。

## 两层结构

- `.github/workflows/ci.yml`
  - checkout、Python 3.12、Node 20；
  - apt 安装 gcc/cmake/make/libsdl2-dev；
  - 全局安装 `lv_font_conv@1.5.3`；
  - 调用 `middleware/tooling/scripts/ci.sh`；**只做环境准备，不承载检查逻辑**
    （`AIUI_TEST_BROWSER` 不设置：浏览器测试保持可选/本地显式开启）；
  - 上传 `test_examples/demo-2s/.aiui/reports/`。
- `middleware/tooling/scripts/ci.sh`
  - 组件拥有的、可本地复跑的检查序列：
    1. `python3 -m unittest discover -s middleware/tests/python -v`（默认套件；含
       `test_gate.py` 非 real-sim 用例、`test_live.py`/`test_gate.py` 的 real-sim 用例
       在 `AIUI_TEST_TOOLCHAIN=1` 时运行，否则自跳过；`AIUI_TEST_BROWSER` 可选）
    2. `python3 -m middleware.tooling.vision.cli selftest`
    3. `fetch-lvgl --version 9.5.0`；若找到 LVGL 9.5.0 源码（`tools/opt/lvgl-9.5.0`
       或 `$PROJECT/.aiui/vendor/lvgl/9.5.0`）→ `gen_lvgl_vocab.py --check`
       （生成词汇清单漂移门禁）
    4. 工具链可用时（gcc + cmake + LVGL）→ `live_smoke.py`：临时工程 live 验收
       smoke（`--sim real` → scenario/inspect/apply → 控制台 HTTP 批准 → 回执 →
       `design approve --receipt` → `extract`/`lint`/`gen --check`，断言回执哈希链 +
       reload ms）；缺工具链时打印 skip 不失败
    5. legacy demo 回归：`gen --force` → `build --clean` → `test` → `verify --no-build`
       （`GATE_LEGACY` 警告是预期的；不阻断）
    6. portable `tools/` 已 bootstrap（`tools/bin/gcc`、`tools/bin/cmake`、
       `tools/opt/lvgl-9.5.0/lvgl.h`）时 → `AIUI_TEST_TOOLCHAIN=1 ... -p test_gate.py
       -k RealSim`（真实沙盒 sim 的构建哈希/回执链用例；非 real-sim 的 gate 用例已在
       步骤 1 跑过）；否则自跳过并提示

> 可选/运行时：`live_smoke.py` 约 30 s（含一次沙盒 C 构建）；真实 sim 的 `test_gate`
> RealSim 用例约 15 s；完整 `AIUI_TEST_TOOLCHAIN=1` 套件本机约 113 s（含 `test_live.py`
> 的真实 sim 热重载/泄漏用例——`ci.sh` 不重复跑完整 `test_live.py`，端到端由
> `live_smoke.py` + `test_gate` RealSim 覆盖；本地可显式跑 gated 套件）。浏览器测试不在
> CI 中强制（`AIUI_TEST_BROWSER` 未设置）。

不把 YAML 复制进 `middleware/`：配置只应有一份，复制会产生漂移。CI 的实质内容
是 `ci.sh`，它才是组件的一部分。

## 本地复跑

```bash
# 与 CI 完全一致的检查
./middleware/tooling/scripts/ci.sh

# 单独跑 live 验收 smoke（临时工程，真实 sim；不触碰 demo-2s）
python3 middleware/tooling/scripts/live_smoke.py

# 可复现性能基准（冷启动 / 热重载 / schema 重建）
python3 middleware/tooling/scripts/bench_live.py

# 完整的 gated Python 套件（含真实 sim 的 test_live/test_gate real-sim）
AIUI_TEST_TOOLCHAIN=1 python3 -m unittest discover -s middleware/tests/python -v

# 更全面的本地验证（含 design check、可选浏览器）
./middleware/tooling/scripts/verify.sh

# 只跑运行时 C 自检
make -C middleware test
```

## 修改流程

1. 先改 `middleware/tooling/scripts/ci.sh`；
2. 如果新增系统依赖，同步 `.github/workflows/ci.yml` 的环境安装步骤；
3. 更新本文件；
4. 本地跑一遍 `ci.sh`。

## 产物

- 报告：`test_examples/demo-2s/.aiui/reports/`
- 构建目录：`test_examples/demo-2s/build/`（不入库）
- 验收包：`test_examples/demo-2s/acceptance/`（不入库）
- live 验收 smoke/bench 在 `mktemp` 临时工程内运行，结束即清理（`--keep` 可保留）
- 可选浏览器测试：仅当显式 `AIUI_TEST_BROWSER=1` 时运行；CI 不设置。
