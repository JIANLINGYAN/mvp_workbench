---
name: aiui-grill
description: Interview the user like a skeptical design reviewer to resolve every missing or ambiguous detail before an aiui live UI (design/app.ui.xml) is built. Use after aiui design ingest, when inputs are images/HTML/Figma/LVGL code/notes, when fonts or assets are missing, or before the human approves in the live console.
---

# aiui grill：把模糊需求问到可实现

目标：在写 `design/app.ui.xml`（UI-MARKUP；legacy 项目才是 `prototype.spec.json`）前，把
「输入里没有、用户也没说」的关键项问清楚，并留下可审计的假设台账。
**宁可多问一句，不要替用户发明业务。**

> live 默认路径：设计真源是 `design/app.ui.xml`（草稿 `design/draft.ui.xml`），
> 批准由人类在 `aiui live` 控制台完成（回执 → `design approve --receipt`）；
> `rules_js`/原始 HTML/CSS/JS 不是可接受的设计表达。legacy HTML 项目仅兼容。

## 输入

先读：

```bash
aiui status --project <dir> --json
aiui design check --project <dir> --json
cat design/evidence.json
cat design/brief.md
```

`evidence.json` 已能证明的（尺寸、颜色、文本、屏幕截图）不要再问。

## 每轮规则

1. **≤5 个问题**，按阻断程度排序。
2. 每个问题都给**推荐默认值**，让用户可以只说「按默认」。
3. 只问三类：缺失、冲突、代价高且不可逆。
4. 用户说「随便」时，给 2–3 个具体选项 + 默认，要求选一个。
5. 问题与答案写进 `design/brief.md`，并同步到 spec 的 `open_questions`：

```json
{"id":"q_display","severity":"blocking","status":"answered",
 "question":"分辨率/色深/输入方式？","answer":"480×480 RGB565 触摸"}
```

`status`：`open` / `assumed` / `answered`。`severity=blocking` 且非 `answered` 时，
`aiui live` 的审计/批准门禁（`L020`–`L027`、`GATE_AUDIT`）与人类回执会拒绝；legacy 项目
由旧 `design approve` 校验拒绝。

## 必答清单（阻断 approve）

| 类别 | 要问清 |
|---|---|
| 显示 | 分辨率、色深、方向、屏幕边框/圆角、DPI/像素比 |
| 输入 | **先问**触摸 / 编码器 / 按键；单指 tap？长按/滑动/多点？SDL 里鼠标模拟触摸是否可接受？必须写进 `meta.input`/`meta.touch` 和 `q_input` |
| 屏幕 | 有哪几屏、进入/退出路径、默认屏、是否要保留返回栈 |
| 交互 | 每个可点/可拖控件 → 命令/事件名、参数、状态变化、视觉反馈 |
| 状态 | subject 类型/范围/单位/默认值、枚举值、字符串长度与存储（flash/ram） |
| 异常 | 空数据、超范围、离线、加载中、休眠/息屏、锁屏 |
| 素材 | 已有/缺失/允许生成？图片来源与 license |
| 字体 | 指定字体文件？要不要中文/多语言？不提供时是否接受内置字体 |
| 性能 | 目标 MCU / RAM / Flash / 帧率预算 / 是否已有 LVGL 工程 |
| 平台 | 屏幕接口（RGB/SPI）、传输（UART/TCP）、是否用 RTOS |

## 素材裁决

| 状态 | 动作 |
|---|---|
| 输入里已有 | 导入到 `design/assets/`，记录 license 与来源 |
| 用户能提供 | 暂停，等文件；明确格式/尺寸/透明通道 |
| 用户允许生成 | 只用内置图标集或程序化 PNG/几何占位，标 `origin=generated`，让用户目视确认 |
| 不允许 | 用文字/几何替代，写 limitation，不假装有图 |

## 字体裁决

- 优先用户提供 TTF/OTF。
- 默认用随组件分发的 Noto Sans（OFL-1.1）；CJK 需要子集转换（P1），当前 demo 用英文。
- 记录 license 到 `design/brief.md`；缺字形必须报 `IR006` 类问题，不能沉默。

## 结束条件

- 所有 blocking 问题 `answered`；
- `design/brief.md` 有目标、屏幕表、交互表、假设台账、素材/字体、性能、明确不做；
- 用户对「假设台账」里的 assumed 项逐条确认或改成 user。

## 反模式

- ❌ 一上来就写 spec/HTML，不问交互。
- ❌ 把「我觉得」写进 brief 当成 user。
- ❌ 一次问 20 个问题。
- ❌ 用户没在 live 控制台批准就 `gen`/`design approve --receipt`；或替用户批准/伪造回执。
- ❌ 私自下载/生成素材不记录 license。
