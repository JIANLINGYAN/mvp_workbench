# tools/ — 本地宿主工具链（不入库）

这个目录放的是**用户在自己机器上安装的工具**，不是组件源码。目录内容被
`.gitignore` 忽略，只有本文件和 `requirements.txt` 纳入版本管理。

组件本身需要：

- Python 3.10+（生成器只用标准库，无 pip 依赖）；
- 设计阶段：Chrome / Edge / Chromium（无头截图与 scenario 自测）；
- 生成 C 工程：gcc/clang、CMake、make、SDL2 开发包；
- LVGL 9.5.0 源码（由 `fetch-lvgl` 或 bootstrap 获取）；
- 可选：Node + `lv_font_conv` 1.5.3（字体转换，缺失时回退内置字体）。

## 安装

```bash
./middleware/tooling/scripts/bootstrap.sh
./middleware/tooling/scripts/bootstrap.sh --check
```

优先使用系统工具链；没有 root 时下载 apt 包并解压到 `tools/sysroot`，在
`tools/bin` 生成 gcc/cmake/ctest/make 包装脚本；LVGL 下载到 `tools/opt`；
可选的 `lv_font_conv` 安装到 `tools/npm`。

安装后目录大致为：

```text
tools/bin/         便携 gcc/cmake/ctest/make 包装
tools/sysroot/     apt 包解压出的头文件与库
tools/opt/         LVGL 源码
tools/npm/         可选 Node 工具（lv_font_conv）
tools/dl/ tools/debs/   下载缓存
```

## 清理

```bash
rm -rf tools/bin tools/sysroot tools/opt tools/npm tools/dl tools/debs
```

保留 `README.md` 与 `requirements.txt` 即可；它们才是入库内容。

## 约定

- 不要提交 `tools/` 下的安装内容；组件代码通过 `COMPONENT_ROOT/tools/...`
  查找工具链。
- 组件安装到项目后，这个目录对应 `.aiui/component/tools/`；bootstrap 会从
  `.aiui/component/middleware/tooling/scripts/` 定位到它。
