# 人类验收（acceptance）

## 两个人类参与点

1. **设计批准（live 默认路径）**：人类在 `aiui live` 控制台查看真实 LVGL 帧、点选/编辑/
   跑 scenario/录 trace，输入自己的批准语并点 Approve → 写
   `design/approved/receipt.json`；agent 只执行
   `aiui design approve --receipt design/approved/receipt.json` 冻结。
   **不能自批、不能 `--confirmation` 单独批准**（`E_GATE`/`GATE_RECEIPT`），MCP 无
   approve 工具（`aiui_design_request_approval` 只返回 `console_url`）。
   legacy HTML 项目的旧 `approval.json` 仅冻结兼容，`lint`/`check` 带 `GATE_LEGACY`
   警告（lint `L009`），不再新建。回执/门禁细节见 `LIVE-API.md` §4、`WORKFLOW.md` §4.1。
2. **最终验收（本文件）**：跑 `acceptance/<project>/run.sh` 的原生 review 程序，点
   Accept/Reject，写 `acceptance.json`。

AI/开发工具是 `aiui` CLI/MCP；人类验收工具是**验收包**，不需要 Python、浏览器或 build 目录。

> **范围**：`acceptance package` 依赖 `aiui verify` 绿与生成 C 工程，当前只适用于
> **legacy HTML 生成 C 路径**（如 `test_examples/demo-2s`）。live 标记路径在本里程碑
> 没有固件 C codegen/verify（`next = firmware codegen pending`），人类验收止于 live
> 控制台回执 + contract/IR/`ui.bin` 投影；不要为 live 项目伪造 `verify` 或验收包。
> `test_examples/demo-2s` 保持 legacy/frozen，不迁移到 UI-MARKUP。

## 生成验收包

```bash
aiui verify --project <dir> --json
aiui acceptance package --project <dir> --json
```

- `package` 要求 `verify.ok == true`；不绿拒绝打包。
- 输出：

```text
acceptance/<project>/
  review                 # 原生 SDL 程序（Windows: review.exe）
  lib/                   # 需要时带 SDL2
  run.sh / run.cmd
  report.html            # 人类报告
  report.json
  references/*.png
  acceptance.json
  README.txt
  package.json
```

## review 程序

- 单窗口：左侧设备（生成的 LVGL 屏），右侧按交互生成的 IO 面板。
- 窗口可自由缩放；设备保持 1:1，面板内容可滚动，底部 Accept/Reject 始终可见。
- 鼠标 = 单指触摸；面板按 `panel.json` 的分组/标签/顺序/主次生成。
- 面板显示 state、最近操作、报告提示；底部 Accept/Reject。
- 自检：`review --selftest`（CI/打包 smoke test）。
- 截图：`SDL_VIDEODRIVER=dummy review --shot out.png`。

## 人类报告

`report.html` 包含：

- 结论（可验收/需修改）；
- 输入方式（鼠标模拟触摸）；
- 每屏 reference / SDL current / heatmap 三联图；
- 从 scenarios 生成的“建议这样试”；
- 已知差异（字体抗锯齿、1–3% 像素、仿真器非真机）；
- 构建/批准哈希。

## 决策

```bash
aiui acceptance status --project <dir> --json
aiui acceptance accept --project <dir> --note "..."
aiui acceptance reject --project <dir> --note "..."
```

- review 写包内 `acceptance.json`；`status` 会同步 workflow。
- `accept` → stage `accepted`，`gates.accepted=true`。
- `reject` → 回到 `verified`，记录 note。

## 范围

- 当前包是 **simulator acceptance**，不是目标板真机验收。
- 触摸 MVP 只实现单指 tap；长按/滑动/多点未实现。
- 真机验收后续通过 `aiui-port` + UART/TCP 传输桥。
