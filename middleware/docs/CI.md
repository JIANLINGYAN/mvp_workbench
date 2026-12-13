# CI（组件回归门禁）

## 归属

CI 是**组件仓库的回归门禁**，不是某个 agent 的私有工具。它验证
`middleware/` 的生成器、视觉工具，以及 `test_examples/demo-2s` 的完整
生成/构建/测试/verify 闭环。

## 为什么 YAML 留在根目录

GitHub Actions 只读取仓库根目录的 `.github/workflows/`，因此该文件无法移入
`middleware/`。根目录的 YAML 只做平台适配，不承载检查逻辑。

## 两层结构

- `.github/workflows/ci.yml`
  - checkout、Python 3.12、Node 20；
  - apt 安装 gcc/cmake/make/libsdl2-dev；
  - 全局安装 `lv_font_conv@1.5.3`；
  - 调用 `middleware/tooling/scripts/ci.sh`；
  - 上传 `test_examples/demo-2s/.aiui/reports/`。
- `middleware/tooling/scripts/ci.sh`
  - 组件拥有的、可本地复跑的检查序列：
    1. `python3 -m unittest discover -s middleware/tests/python -v`
    2. `python3 -m middleware.tooling.vision.cli selftest`
    3. `fetch-lvgl --version 9.5.0`
    4. `gen --force`
    5. `build --clean`
    6. `test`
    7. `verify --no-build`

不把 YAML 复制进 `middleware/`：配置只应有一份，复制会产生漂移。CI 的实质内容
是 `ci.sh`，它才是组件的一部分。

## 本地复跑

```bash
# 与 CI 完全一致的检查
./middleware/tooling/scripts/ci.sh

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
