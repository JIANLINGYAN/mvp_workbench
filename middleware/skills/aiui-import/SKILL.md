---
name: aiui-import
description: Turn images, web pages, Figma exports, LVGL IDE code and existing projects into aiui design evidence. Use when the user provides references, before the grill/prototype stage, or when migrating an existing LVGL project.
---

# aiui import：把任何输入变成同一份 evidence

目标：所有输入先变成 `design/evidence.json`，再进入同一条 grill → live 草稿/标记 →
人类回执批准流程。**没有绕过设计阶段的导入捷径。**

> live 默认路径：`ui_draft.draft_from_evidence(project, write=True)` 会把 evidence 变成
> `design/draft.ui.xml`（`DRAFTxxx` 诊断；可编译草稿），审阅后推广为 `design/app.ui.xml`，
> 再过 `aiui live` → 人类控制台批准 → `design approve --receipt`。legacy HTML 项目才把
> 导入结果写成 `prototype.spec.json`；不要把旧 HTML 当成新设计入口。

## 命令

```bash
# 图片 / 外部 HTML 参考
aiui import ref --project <dir> <files-or-dirs...> --json

# LVGL IDE 导出 C → spec 草稿（源码级）
aiui import lvgl-c --project <dir> --src <dir> --width 480 --height 480 --json
# 面板/交互仍需 grill；生成面板会从 spec 的 interactions 派生
# 草稿在 design/imports/lvgl-c/；live：用 ui_draft 生成 design/draft.ui.xml（或手写 app.ui.xml）
# legacy：确认后再 --apply 写入 prototype.spec.json
```

会复制输入到 `design/inputs/`，并记录 kind/置信度/可提取项/限制/待问问题。

## 各输入的诚实边界

| 输入 | 能拿到 | 拿不到 | 阶段 |
|---|---|---|---|
| 图片 PNG/JPG | 像素参考、尺寸、配色线索 | 控件层级、交互、字体名 | P0 |
| 外部 HTML/网页 | headless 渲染的像素参考、标题/元素计数 | 稳定结构（自由 CSS/DOM 不可逆） | P0（像素）/P2（DOM） |
| LVGL IDE 导出 C | 源码级解析：screen init、控件创建、pos/size、文本、字面颜色、圆角 | 事件回调、运行时状态、图片/字体 | P1（源码级已实现） |
| 既有工程 | 文件清单、可直接编进 sim 的源码 | 业务规则 | P1（wrap 模式） |
| Figma | REST FRAME/TEXT/RECTANGLE → spec 草稿（需 token） | 图片填充、交互、字体许可 | P2（转换器已实现） |
| 文字/文档 | 交互描述、约束 | 视觉细节 | P0 |

> 图片**不会**被当作结构来源；不要声称已经提取控件树。外部 HTML（例如仓库里的
> `test_examples/html/` 目录）是**输入样本**，不是固定格式原型；固定格式只由 `prototype.spec.json`
> 构建。

## 导入后

1. 读 `evidence.json` 的 `limitations` 与 `suggested_questions`。
2. 用 `aiui-grill` 补齐：交互、字体、素材、异常态、性能/平台。
3. live：写 `design/draft.ui.xml`/`design/app.ui.xml`，走 `aiui-prototype` 与 `aiui live`；
   legacy：写 `prototype.spec.json`，走旧 HTML 流程（带 `GATE_LEGACY`）。

## 从既有 LVGL 工程迁移（P1）

- 首选 `--mode wrap`：保留原页面 C 不动，只生成绑定桥 + sim + 面板 + 测试；
- 结构导入用运行时对象树内省（编译成共享库 + `dlopen`），事件仍需人工映射；
- Windows 无 `dlopen` 时退化为源码正则 + 位置 id，必须把保真度降级写进 evidence。

## 反模式

- ❌ 把外部 HTML 直接当 `prototype.html`。
- ❌ 从截图猜业务规则。
- ❌ 不记录素材 license。
- ❌ 导入后跳过 grill 直接 approve。
