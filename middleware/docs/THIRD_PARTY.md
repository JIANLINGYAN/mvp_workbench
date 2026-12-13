# 第三方素材与许可

## 字体

**Noto Sans** — SIL Open Font License 1.1 (OFL-1.1)

- 版权：Copyright 2022 The Noto Project Authors
  (<https://github.com/notofonts/latin-greek-cyrillic>)
- 用途：`test_examples/demo-2s` 原型与后续 LVGL 字体转换。
- 文件：
  - `test_examples/demo-2s/design/assets/fonts/NotoSansLatin-Regular.woff`
    （Google Fonts 的 Latin 子集，用于 HTML 原型渲染）
  - `test_examples/demo-2s/design/assets/fonts/NotoSans-Regular.ttf`
    （完整 TTF，保留给 P0-B/P1 的 LVGL 字体转换）
  - `test_examples/demo-2s/design/assets/fonts/OFL-1.1.txt`（OFL 全文）
  - `test_examples/demo-2s/design/assets/fonts/NotoSans-LICENSE.txt`（Debian 打包版权说明）
- OFL 要求随字体分发许可证全文；本项目已包含。字体本身不得单独售卖。

## 图标

`test_examples/demo-2s/design/assets/icon_sun.png`

- 由 aiui 的演示脚本用几何图元生成，无第三方来源。
- 以 CC0-1.0 释出，仅用于 demo。

## 工具链

- Python 3.10+ 标准库；无第三方 Python 依赖（工具链/浏览器除外）。
- 浏览器：Chrome / Edge / Chromium（用户自备），仅用于本地渲染/截图。
- LVGL 9.5.0：MIT；由 `fetch-lvgl`/bootstrap 下载到 `tools/opt` 或项目
  `.aiui/vendor`，按其 LICENSE 分发。
- `lv_font_conv` 1.5.3（Node，MIT）为字体转换工具；bootstrap 用 pnpm 安装到
  `tools/npm`，不随生成固件分发。
- 便携 GCC/CMake/SDL2 来自 Ubuntu/Debian 包，仅用于本地构建；不随仓库分发。

## 报告字体

`middleware/generator/aiui/assets/NotoSansSC-subset.woff2` 与 `NotoSansLatin-Regular.woff`
用于人类验收报告的 `report.html` 内嵌字体（SIL OFL-1.1），不链接进固件。
见 `middleware/generator/aiui/assets/README.md`。

## 面板字体

`middleware/tooling/devpanel/static/AIUISans.woff` 是 Noto Sans Latin 子集（OFL-1.1），
与 `test_examples/demo-2s` 使用的是同一字体；许可证见
`middleware/tooling/devpanel/static/AIUISans-OFL-1.1.txt`。
