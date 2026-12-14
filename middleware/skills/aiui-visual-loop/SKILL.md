---
name: aiui-visual-loop
description: Read aiui verify reports, attribute pixel/structure/leak/perf failures, and decide whether to change the design (spec) or the generator. Use after aiui verify fails, or when comparing an SDL frame with a reference/heatmap.
---

# aiui visual loop：让报告变成下一步动作

> 本 skill 覆盖 **legacy HTML → 生成 C** 的 `verify` 报告（像素/结构/泄漏/性能）。
> live 默认路径没有 `verify` 参考图门禁：live 的真实帧、覆盖率、审计与回执见
> `LIVE-API.md` / `aiui-workflow`；视觉改动请在 `aiui live` 控制台重新 review 并让
> 人类重新批准回执。

## 先读

```bash
aiui verify --project <dir> --json
# 或
cat .aiui/reports/verify-*/report.json
```

只看三件事：
1. `failures[]`（人类可读）；
2. 每屏 `pixel.regions/boxes` 与 `structure.missing/moved/type_mismatch`；
3. `leak.delta` 与 `perf`。

## 归因

| 现象 | 优先怀疑 | 动作 |
|---|---|---|
| 整体位移/缩放 | 布局/字号/对齐 | 改 spec 的 layout/style，重 build/shot/approve/gen |
| 局部文本缺失/乱码 | 字体子集/绑定 fmt/文本溢出 | 补字形、改 fmt、检查 label 宽度 |
| 颜色/圆角/阴影差 | theme token 或控件默认主题 | 改 spec token 或生成器 widget theme |
| 控件缺失/多余 | IR 漏生成/多生成 | 先看 `structure.missing`；修 spec 或生成器 |
| 结构 F1 低但像素还行 | 控件树/ID/几何 | 检查 `moved`/`type_mismatch`，不要只调阈值 |
| heap delta 超预算 | 观察者/屏幕未销毁/字符串缓冲 | 查 `lv_mem_monitor` 与 `aiui_view_destroy` 顺序 |
| 帧耗时高 | 全量重绘/动画/大图 | 查 perf，减动画/图片/控件数 |

## 规则

- **只改设计**：视觉/结构/文案/交互变化 → live 改 `design/app.ui.xml` 并重走 live 回执；
  legacy 改 `prototype.spec.json`，重新 build + shot +
  让用户重批 + gen + verify。不要直接改生成的 C。
- **只改生成器**：确实是映射 bug（例如带默认主题色的 slider）→ 修 `middleware/generator/aiui/codegen.py`，
  重新 gen，并加回归测试。
- 像素阈值不是万能：先看 heatmap 是否只是文字抗锯齿/1px 偏移；若是，调 `ignore`/阈值，
  不要为了过门禁移动元素。
- 最多 3 轮；每轮记录「改了什么、指标变化」。仍不过则上报差异与未决项。

## 产出

- 新的 `budget.json`（如确需）与 `verify` 报告；
- 变更清单：spec 字段/生成器文件/重批记录；
- 给用户的 1–3 张 heatmap/对比图。
